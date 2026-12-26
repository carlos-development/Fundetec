"""Transactional BRE-B notices, verified recipients and stale-message suppression."""

from uuid import UUID

from allauth.account.models import EmailAddress
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from financiacion_educativa.choices import CodigoMensajeCorreoEducativo as Codigo
from financiacion_educativa.models import SolicitudFinanciacionEducativa
from financiacion_educativa.models_libro import MovimientoLibroEducativo
from financiacion_educativa.models_recaudos import ReporteRecaudoEducativo
from financiacion_educativa.services.autorizacion import usuario_es_propietario_solicitud
from financiacion_educativa.services.correos import ConfiguracionSMTPInvalida, normalizar_destinatario
from financiacion_educativa.services.participantes import solicitud_requiere_tutor


CODIGOS_PAGO = frozenset({Codigo.BREB_REPORT_RECEIVED, Codigo.BREB_INCOME_CONFIRMED, Codigo.BREB_PAYMENT_APPLIED})


class DestinatarioPagoNoVerificado(Exception):
    codigo = 'PAYMENT_RECIPIENT_UNVERIFIED'


class AvisoPagoSustituido(Exception):
    codigo = 'PAYMENT_NOTICE_SUPERSEDED'


class NotificacionesPagoDeshabilitadas(Exception):
    codigo = 'PAYMENT_NOTIFICATIONS_DISABLED'


class LeasePagoPerdido(Exception):
    codigo = 'DELIVERY_NOT_STARTED'


def destinatario_verificado(solicitud):
    if solicitud_requiere_tutor(solicitud):
        responsables = list(solicitud.participantes.filter(
            responsable_contractual=True, roles__rol='GUARDIAN', roles__solicitud_id=solicitud.pk,
        ).select_related('usuario'))
        if len(responsables) != 1:
            return None
        tutor = responsables[0]
        if not tutor.roles.filter(rol='PRINCIPAL_DEBTOR', solicitud_id=solicitud.pk).exists():
            return None
        usuario = tutor.usuario
        if not usuario and solicitud.usuario and solicitud.usuario.email.casefold() == tutor.correo.casefold():
            usuario = solicitud.usuario
        correo = tutor.correo
    else:
        # Unknown age is not evidence that the addressee is an adult.
        estudiante = solicitud.roles_participantes.filter(rol='STUDENT').select_related('participante').first()
        if not (estudiante.participante.fecha_nacimiento if estudiante else solicitud.fecha_nacimiento_estudiante):
            return None
        usuario, correo = solicitud.usuario, solicitud.correo
        if not usuario_es_propietario_solicitud(usuario, solicitud):
            return None
    if not usuario or not usuario.is_active:
        return None
    try:
        correo = normalizar_destinatario(correo)
    except ConfiguracionSMTPInvalida:
        return None
    if not EmailAddress.objects.filter(user=usuario, email__iexact=correo, verified=True).exists():
        return None
    return correo


PREFIJO_LIBRO = 'breb:libro:'


def movimiento_aviso(outbox):
    """The unique outbox key points to the immutable journal entry, never just the report."""
    clave = getattr(outbox, 'clave_idempotencia', '')
    if not clave.startswith(PREFIJO_LIBRO):
        return None
    try:
        identificador = UUID(clave.removeprefix(PREFIJO_LIBRO))
        if clave != f'{PREFIJO_LIBRO}{identificador}' or outbox.codigo_mensaje != Codigo.BREB_PAYMENT_APPLIED:
            raise ValueError
        return MovimientoLibroEducativo.objects.get(
            pk=identificador, ingreso__reporte_id=outbox.reporte_recaudo_id,
            fotografia__solicitud_id=outbox.solicitud_id,
        )
    except (ValueError, MovimientoLibroEducativo.DoesNotExist) as exc:
        raise ValidationError('Movimiento de pago no válido para esta solicitud.') from exc


def registrar_aviso_movimiento(movimiento):
    return _registrar(movimiento.ingreso.reporte, Codigo.BREB_PAYMENT_APPLIED,
                      f'{PREFIJO_LIBRO}{movimiento.pk}')


def registrar_aviso_pago(*, reporte, evento):
    return _registrar(reporte, evento, f'breb:{evento}:{reporte.pk}')


def _registrar(reporte, evento, clave):
    from financiacion_educativa.services.outbox_correos import crear_intencion_correo

    if evento not in CODIGOS_PAGO:
        raise ValueError('Evento de pago no permitido.')
    correo = destinatario_verificado(reporte.solicitud)
    return crear_intencion_correo(
        solicitud=reporte.solicitud, tipo_evento=evento, codigo_mensaje=evento,
        clave_idempotencia=clave,
        destinatarios=[correo] if correo else [], reporte_recaudo=reporte,
    )


def validar_vigencia(outbox, reporte):
    if reporte.solicitud_id != outbox.solicitud_id:
        raise ValidationError('Referencia de aviso de pago no valida.')
    ingreso = getattr(reporte, 'conciliacion', None)
    aplicado = ingreso is not None and hasattr(ingreso, 'aplicacion')
    codigo = outbox.codigo_mensaje
    if codigo == Codigo.BREB_REPORT_RECEIVED:
        if reporte.origen != 'PAYER' or ingreso or hasattr(reporte, 'rechazo') or hasattr(reporte, 'vinculo'):
            raise AvisoPagoSustituido()
    elif codigo == Codigo.BREB_INCOME_CONFIRMED:
        if aplicado or (ingreso and ingreso.movimientos_libro.exists()):
            raise AvisoPagoSustituido()
        if ingreso is None:
            raise ValidationError('El aviso requiere una conciliacion persistida.')
    elif codigo == Codigo.BREB_PAYMENT_APPLIED:
        movimiento = movimiento_aviso(outbox)
        if movimiento:
            if hasattr(movimiento, 'compensacion'):
                raise AvisoPagoSustituido()
        elif not aplicado:
            raise ValidationError('El aviso requiere una aplicacion persistida.')


def validar_aviso_actual(outbox, reporte):
    if not settings.FINANCIACION_EDUCATIVA_BREB_PAYMENT_EMAILS_ENABLED:
        raise NotificacionesPagoDeshabilitadas()
    validar_vigencia(outbox, reporte)
    correo = destinatario_verificado(reporte.solicitud)
    if not correo or outbox.destinatarios != [correo]:
        raise DestinatarioPagoNoVerificado()


@transaction.atomic
def entregar_aviso_pago(outbox, lease_id, enviar):
    # Match the lock order used by both ledgers, including compensation.
    solicitud = SolicitudFinanciacionEducativa.objects.select_for_update().get(pk=outbox.solicitud_id)
    if solicitud.estado == 'CANCELLED':
        raise AvisoPagoSustituido()
    reporte = ReporteRecaudoEducativo.objects.select_for_update().get(pk=outbox.reporte_recaudo_id)
    actual = type(outbox).objects.select_for_update().get(pk=outbox.pk)
    if (actual.estado != 'SENDING' or actual.lease_id != lease_id
            or actual.lease_vence_en <= timezone.now()):
        raise LeasePagoPerdido()
    if actual.clave_idempotencia != outbox.clave_idempotencia or actual.solicitud_id != solicitud.pk:
        raise LeasePagoPerdido()
    validar_aviso_actual(actual, reporte)
    outbox.destinatarios = actual.destinatarios
    enviar(reporte)
