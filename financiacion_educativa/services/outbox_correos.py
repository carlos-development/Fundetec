import hashlib
import inspect
import logging
import secrets
import smtplib
import socket
import uuid
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.mail import get_connection
from django.db import IntegrityError, connection, transaction
from django.db.models import Count, Q
from django.utils import timezone

from financiacion_educativa.choices import (
    CodigoMensajeCorreoEducativo,
    EstadoEnlaceCapturaMovil,
    EstadoEntregaCapturaMovil,
    EstadoEntregaInvitacion,
    EstadoInvitacionContinuacion,
    EstadoOutboxCorreoEducativo,
    EstadoSolicitudFinanciacion,
    OrigenEntregaInvitacion,
    TipoEventoCorreoEducativo,
    TipoEventoEnlaceCapturaMovil,
    TipoEventoInvitacion,
)
from financiacion_educativa.models import (
    ConfiguracionAnexoMatriculaEducativa,
    DestinatarioNotificacionInstitucionalEducativa,
    EnlaceCapturaMovil,
    EntregaCorreoEstadoSolicitud,
    EntregaInvitacionContinuacion,
    OutboxCorreoEducativo,
    SolicitudFinanciacionEducativa,
)
from financiacion_educativa.services.correos import (
    ASUNTO_CAPTURA_MOVIL,
    ASUNTO_EXPEDIENTE_RECIBIDO,
    ConfiguracionSMTPInvalida,
    SMTP_BACKENDS,
    construir_correo_correccion_automatica,
    construir_correo_copia_educativa,
    construir_correo_continuacion_automatica,
    construir_correo_decision_educativa,
    construir_correo_expediente_recibido,
    construir_correo_nueva_solicitud_interna,
    normalizar_destinatario,
    validar_configuracion_smtp,
)
from financiacion_educativa.services.marca_institucional import logos_correo_de_solicitud
from financiacion_educativa.services.notificaciones_pagos import CODIGOS_PAGO
from financiacion_educativa.services.notificaciones_plan_contractual import CODIGO_PLAN


logger = logging.getLogger(__name__)
EVENTOS_AUDITABLES_ESTUDIANTE = frozenset({
    *CODIGOS_PAGO,
    TipoEventoCorreoEducativo.INITIAL_INVITATION,
    TipoEventoCorreoEducativo.INVITATION_REISSUE,
    TipoEventoCorreoEducativo.CONTINUATION_REMINDER_1H,
    TipoEventoCorreoEducativo.CONTINUATION_REMINDER_6H,
    TipoEventoCorreoEducativo.CONTINUATION_REMINDER_24H,
    TipoEventoCorreoEducativo.CONTINUATION_REMINDER_48H,
    TipoEventoCorreoEducativo.MOBILE_CAPTURE_LINK,
    TipoEventoCorreoEducativo.DOSSIER_RECEIVED,
    TipoEventoCorreoEducativo.REVIEW_DECISION,
    TipoEventoCorreoEducativo.AUTOMATIC_CORRECTION,
    TipoEventoCorreoEducativo.AUTOMATIC_CONTINUATION,
})
DESTINO_CORRECCION_JOWALTH = 'direcciondeoperaciones@fundetec.edu.co'
CODIGOS_COPIA = frozenset({
    CodigoMensajeCorreoEducativo.INSTITUTIONAL_CORRECTION,
    CodigoMensajeCorreoEducativo.AUDIT_COPY,
    CodigoMensajeCorreoEducativo.INSTITUTIONAL_INITIAL_NOTIFICATION,
})
ESTADOS_RECLAMABLES = {
    EstadoOutboxCorreoEducativo.PENDING,
    EstadoOutboxCorreoEducativo.RETRYING,
}
CODIGOS_TEMPORALES = {
    'PLAN_NOTIFICATIONS_DISABLED',
    'PAYMENT_NOTIFICATIONS_DISABLED',
    'SMTP_CONNECT_ERROR',
    'SMTP_TEMPORARY_ERROR',
    'DELIVERY_NOT_STARTED',
}
CODIGOS_PERMANENTES = {
    'PLAN_RECIPIENT_NO_ACCESS',
    'PLAN_RECIPIENT_UNVERIFIED',
    'PLAN_GUARDIAN_UNDEFINED',
    'PLAN_RECIPIENT_CHANGED',
    'PLAN_VERSION_UNAVAILABLE',
    'PAYMENT_RECIPIENT_UNVERIFIED',
    'SMTP_CONFIGURATION_ERROR',
    'SMTP_AUTHENTICATION_ERROR',
    'SMTP_RECIPIENT_REFUSED',
    'MESSAGE_CONTEXT_INVALID',
    'INVITATION_NO_LONGER_ELIGIBLE',
}


class EntregaCorreoNoIniciada(Exception):
    codigo = 'DELIVERY_NOT_STARTED'


class EntregaCorreoAmbigua(Exception):
    codigo = 'SMTP_DELIVERY_AMBIGUOUS'


class CorreoSolicitudCancelada(Exception):
    codigo = 'APPLICATION_CANCELLED'


class EntregaInvitacionNoElegible(Exception):
    codigo = 'INVITATION_NO_LONGER_ELIGIBLE'


@dataclass(frozen=True)
class ResultadoProcesoOutbox:
    procesado: bool
    outbox_id: object = None
    estado: str = ''
    codigo: str = ''


def _hash_evento(clave):
    return hashlib.sha256(clave.encode('utf-8')).hexdigest()


def _message_id(clave):
    dominio = str(getattr(settings, 'PRIMARY_DOMAIN_HOST', 'aprobado.com.co'))
    dominio = ''.join(c for c in dominio.lower() if c.isalnum() or c in '.-')
    if not dominio:
        dominio = 'aprobado.com.co'
    return f'<edu-{_hash_evento(clave)}@{dominio}>'


def _normalizar_lista(correos):
    resultado = []
    for correo in correos or []:
        normalizado = normalizar_destinatario(correo)
        if normalizado not in resultado:
            resultado.append(normalizado)
    if not resultado:
        raise ValidationError('El correo educativo requiere destinatario.')
    return resultado


def crear_intencion_correo(
    *,
    solicitud,
    tipo_evento,
    clave_idempotencia,
    codigo_mensaje,
    destinatarios,
    destinatarios_copia=(),
    contexto=None,
    entrega_invitacion=None,
    enlace_captura=None,
    decision=None,
    correo_origen=None,
    reporte_recaudo=None,
    plan_contractual=None,
    plan_destinatario_usuario=None,
):
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError('La intencion de correo debe crearse atomicamente.')
    es_pago = codigo_mensaje in CODIGOS_PAGO
    es_plan = codigo_mensaje == CODIGO_PLAN
    sin_destinatario_pago = es_pago and not destinatarios
    sin_destinatario_plan = es_plan and not destinatarios
    destinatarios = [] if sin_destinatario_pago or sin_destinatario_plan else _normalizar_lista(destinatarios)
    if es_plan and (plan_contractual is None or plan_contractual.solicitud_id != solicitud.pk):
        raise ValidationError('El aviso requiere una version del plan de la misma solicitud.')
    if not es_plan and (plan_contractual is not None or plan_destinatario_usuario is not None):
        raise ValidationError('Solo el aviso del plan admite version y cuenta de destino.')
    if es_plan and (contexto or destinatarios_copia or tipo_evento != CODIGO_PLAN):
        raise ValidationError('El aviso del plan no admite copias ni contexto personalizado.')
    if es_pago and (reporte_recaudo is None or reporte_recaudo.solicitud_id != solicitud.pk):
        raise ValidationError('El aviso de pago requiere un reporte de la misma solicitud.')
    if reporte_recaudo is not None and not es_pago:
        raise ValidationError('Solo los avisos de pago admiten un reporte de recaudo.')
    copias = (
        [
            correo
            for correo in _normalizar_lista(destinatarios_copia)
            if correo not in destinatarios
        ]
        if destinatarios_copia
        else []
    )
    clave = str(clave_idempotencia).strip()
    if not clave or len(clave) > 180:
        raise ValidationError('La clave idempotente del correo no es valida.')
    es_copia = codigo_mensaje in CODIGOS_COPIA
    if es_copia:
        if correo_origen is None:
            raise ValidationError('La copia requiere un correo original.')
        if correo_origen.correo_origen_id:
            raise ValidationError('Una copia educativa no puede generar otra copia.')
        if correo_origen.estado != EstadoOutboxCorreoEducativo.SENT:
            raise ValidationError('El correo original aun no esta confirmado como SENT.')
        if correo_origen.solicitud_id != solicitud.pk:
            raise ValidationError('La copia y el correo original deben pertenecer a la misma solicitud.')
        if codigo_mensaje == CodigoMensajeCorreoEducativo.INSTITUTIONAL_CORRECTION and (
            destinatarios != [DESTINO_CORRECCION_JOWALTH] or not _correccion_institucional_habilitada(correo_origen)
        ):
            raise ValidationError('La corrección no admite este destino institucional.')
        if copias or contexto:
            raise ValidationError('La copia educativa no admite CC ni contexto persistido.')
    elif correo_origen is not None:
        raise ValidationError('Solo las copias educativas admiten correo original.')
    defaults = {
        'solicitud': solicitud,
        'tipo_evento': tipo_evento,
        'evento_logico': _hash_evento(clave),
        'destinatarios': destinatarios,
        'destinatarios_copia': copias,
        'codigo_mensaje': codigo_mensaje,
        'contexto': contexto or {},
        'maximo_intentos': settings.FINANCIACION_EDUCATIVA_EMAIL_OUTBOX_MAX_ATTEMPTS,
        'message_id': _message_id(clave),
        'entrega_invitacion': entrega_invitacion,
        'enlace_captura': enlace_captura,
        'decision': decision,
        'correo_origen': correo_origen,
        'reporte_recaudo': reporte_recaudo,
        'plan_contractual': plan_contractual,
        'plan_destinatario_usuario': plan_destinatario_usuario,
    }
    if sin_destinatario_pago:
        defaults.update(estado=EstadoOutboxCorreoEducativo.FAILED,
            codigo_ultimo_error='PAYMENT_RECIPIENT_UNVERIFIED')
    if sin_destinatario_plan:
        defaults.update(estado=EstadoOutboxCorreoEducativo.FAILED,
            codigo_ultimo_error='PLAN_RECIPIENT_UNVERIFIED')
    try:
        outbox, creado = OutboxCorreoEducativo.objects.get_or_create(
            clave_idempotencia=clave,
            defaults=defaults,
        )
    except IntegrityError:
        outbox = OutboxCorreoEducativo.objects.get(clave_idempotencia=clave)
        creado = False
    if (
        outbox.solicitud_id != solicitud.pk
        or outbox.codigo_mensaje != codigo_mensaje
        or outbox.correo_origen_id != getattr(correo_origen, 'pk', None)
        or outbox.reporte_recaudo_id != getattr(reporte_recaudo, 'pk', None)
        or outbox.plan_contractual_id != getattr(plan_contractual, 'pk', None)
    ):
        raise ValidationError('La clave idempotente pertenece a otro correo.')
    return outbox, creado


def _asunto_original(outbox):
    if outbox.codigo_mensaje in CODIGOS_PAGO:
        from financiacion_educativa.services.correos_pagos import presentacion_pago
        return presentacion_pago(outbox)['titulo'] + ' | Aprobado'
    from financiacion_educativa.services.mensajes_correccion import TITULO_CORRECCION
    if outbox.codigo_mensaje == CodigoMensajeCorreoEducativo.INVITATION:
        from financiacion_educativa.services.entrega_invitaciones import (
            contenido_correo_invitacion,
        )
        return contenido_correo_invitacion(outbox.tipo_evento)['subject']
    asuntos = {
        CodigoMensajeCorreoEducativo.MOBILE_CAPTURE: ASUNTO_CAPTURA_MOVIL,
        CodigoMensajeCorreoEducativo.DOSSIER_RECEIVED: ASUNTO_EXPEDIENTE_RECIBIDO,
        CodigoMensajeCorreoEducativo.AUTOMATIC_CORRECTION: (
            TITULO_CORRECCION
        ),
        CodigoMensajeCorreoEducativo.AUTOMATIC_CONTINUATION: (
            'Tu expediente educativo esta listo para continuar a firma'
        ),
    }
    if outbox.codigo_mensaje == CodigoMensajeCorreoEducativo.REVIEW_DECISION:
        return {
            'APPROVED': 'Tu expediente fue aprobado para continuar a firma',
            'REJECTED': 'Resultado de tu solicitud educativa',
            'CORRECTION_REQUESTED': (
                'Necesitamos una correccion en tu solicitud educativa'
            ),
        }.get(outbox.decision.tipo, 'Resultado de tu solicitud educativa')
    return asuntos.get(outbox.codigo_mensaje, 'Comunicacion educativa')


def _crear_copia_post_envio(*, original, codigo_mensaje, destinatarios):
    tipo_evento = {
        CodigoMensajeCorreoEducativo.INSTITUTIONAL_CORRECTION: TipoEventoCorreoEducativo.INSTITUTIONAL_CORRECTION,
        CodigoMensajeCorreoEducativo.AUDIT_COPY: (
            TipoEventoCorreoEducativo.AUDIT_COPY
        ),
        CodigoMensajeCorreoEducativo.INSTITUTIONAL_INITIAL_NOTIFICATION: (
            TipoEventoCorreoEducativo.INSTITUTIONAL_INITIAL_NOTIFICATION
        ),
    }[codigo_mensaje]
    clave = f'{codigo_mensaje.lower()}:{original.pk}'
    return crear_intencion_correo(
        solicitud=original.solicitud,
        tipo_evento=tipo_evento,
        clave_idempotencia=clave,
        codigo_mensaje=codigo_mensaje,
        destinatarios=destinatarios,
        contexto={},
        correo_origen=original,
    )


def _correccion_institucional_habilitada(original):
    es_correccion = original.tipo_evento == TipoEventoCorreoEducativo.AUTOMATIC_CORRECTION or (
        original.tipo_evento == TipoEventoCorreoEducativo.REVIEW_DECISION and original.decision_id
        and original.decision.tipo == 'CORRECTION_REQUESTED'
    )
    return es_correccion and ConfiguracionAnexoMatriculaEducativa.objects.filter(
        institucion_id=original.solicitud.institucion_id, perfil='JOWALTH_ACADEMY',
        copiar_correcciones_jowalth=True,
    ).exists()


@transaction.atomic
def recuperar_copia_correccion_institucional(original_id):
    """Crea únicamente la intención faltante del original enviado; nunca lo vuelve a despachar."""
    original = OutboxCorreoEducativo.objects.select_for_update().get(
        pk=original_id, estado=EstadoOutboxCorreoEducativo.SENT, correo_origen__isnull=True)
    if not _correccion_institucional_habilitada(original):
        raise ValidationError('El original no corresponde a una corrección institucional habilitada.')
    return _crear_copia_post_envio(original=original, codigo_mensaje=CodigoMensajeCorreoEducativo.INSTITUTIONAL_CORRECTION,
                                  destinatarios=[DESTINO_CORRECCION_JOWALTH])


def _programar_copias_post_envio(original):
    if original.correo_origen_id or original.tipo_evento not in EVENTOS_AUDITABLES_ESTUDIANTE:
        return

    destinatarios_auditoria = getattr(
        settings,
        'EDUCATIONAL_AUDIT_NOTIFICATION_EMAILS',
        (),
    )
    if destinatarios_auditoria:
        try:
            with transaction.atomic():
                _crear_copia_post_envio(
                    original=original,
                    codigo_mensaje=CodigoMensajeCorreoEducativo.AUDIT_COPY,
                    destinatarios=destinatarios_auditoria,
                )
        except Exception as error:
            logger.error(
                'Copia educativa omitida: outbox_id=%s codigo=AUDIT_COPY_CREATE_FAILED clase=%s',
                original.pk,
                error.__class__.__name__,
            )
    else:
        logger.info(
            'Copia educativa omitida: outbox_id=%s codigo=NO_AUDIT_RECIPIENTS',
            original.pk,
        )

    try:
        with transaction.atomic():
            if _correccion_institucional_habilitada(original):
                _crear_copia_post_envio(original=original, codigo_mensaje=CodigoMensajeCorreoEducativo.INSTITUTIONAL_CORRECTION,
                                        destinatarios=[DESTINO_CORRECCION_JOWALTH])
    except Exception as error:
        logger.error('Copia educativa omitida: outbox_id=%s codigo=CORRECTION_COPY_CREATE_FAILED clase=%s',
                     original.pk, error.__class__.__name__)
    if original.tipo_evento != TipoEventoCorreoEducativo.INITIAL_INVITATION:
        return
    try:
        with transaction.atomic():
            if (
                not original.entrega_invitacion_id
                or original.entrega_invitacion.origen
                != OrigenEntregaInvitacion.INITIAL
            ):
                return
            destinatarios_institucion = list(
                DestinatarioNotificacionInstitucionalEducativa.objects.filter(
                    institucion_id=original.solicitud.institucion_id,
                    activo=True,
                ).values_list('correo', flat=True)
            )
            if not destinatarios_institucion:
                logger.info(
                    'Copia educativa omitida: outbox_id=%s '
                    'codigo=NO_INSTITUTION_RECIPIENTS',
                    original.pk,
                )
                return
            _crear_copia_post_envio(
                original=original,
                codigo_mensaje=(
                    CodigoMensajeCorreoEducativo.INSTITUTIONAL_INITIAL_NOTIFICATION
                ),
                destinatarios=destinatarios_institucion,
            )
    except Exception as error:
        logger.error(
            'Copia educativa omitida: outbox_id=%s '
            'codigo=INSTITUTION_COPY_CREATE_FAILED clase=%s',
            original.pk,
            error.__class__.__name__,
        )


def conciliar_copias(*, solicitud_id=None, outbox_id=None, limite=100, dry_run=True):
    """Recuperacion explicita y acotada; no entrega ni reenvia correos."""
    if not (solicitud_id or outbox_id) or not 1 <= limite <= 100:
        raise ValidationError('Indique solicitud u outbox y un limite entre 1 y 100.')
    originales = OutboxCorreoEducativo.objects.filter(
        estado=EstadoOutboxCorreoEducativo.SENT,
        correo_origen__isnull=True,
        tipo_evento__in=EVENTOS_AUDITABLES_ESTUDIANTE,
    )
    if solicitud_id:
        originales = originales.filter(solicitud_id=solicitud_id)
    if outbox_id:
        originales = originales.filter(pk=outbox_id)
    ids = list(originales.order_by('creada_en', 'pk').values_list('pk', flat=True)[:limite])
    creadas = 0
    if not dry_run:
        for pk in ids:
            with transaction.atomic():
                original = originales.select_for_update().filter(pk=pk).first()
                if original is None:
                    continue
                antes = original.copias_secundarias.count()
                _programar_copias_post_envio(original)
                creadas += original.copias_secundarias.count() - antes
    return {'originales': len(ids), 'copias_creadas': creadas}


def crear_correo_expediente_recibido(*, solicitud):
    return crear_intencion_correo(
        solicitud=solicitud,
        tipo_evento=TipoEventoCorreoEducativo.DOSSIER_RECEIVED,
        clave_idempotencia=f'dossier-received:{solicitud.pk}',
        codigo_mensaje=CodigoMensajeCorreoEducativo.DOSSIER_RECEIVED,
        destinatarios=[solicitud.correo],
        contexto={},
    )


def crear_correo_decision(*, solicitud, decision, entrega_legacy=None):
    return crear_intencion_correo(
        solicitud=solicitud,
        tipo_evento=TipoEventoCorreoEducativo.REVIEW_DECISION,
        clave_idempotencia=f'review-decision:{decision.pk}',
        codigo_mensaje=CodigoMensajeCorreoEducativo.REVIEW_DECISION,
        destinatarios=[solicitud.correo],
        decision=decision,
        contexto={},
    )


def crear_correo_correccion_automatica(*, solicitud, proceso_id, requisitos):
    from financiacion_educativa.services.mensajes_correccion import razones_correccion_documental
    return crear_intencion_correo(
        solicitud=solicitud,
        tipo_evento=TipoEventoCorreoEducativo.AUTOMATIC_CORRECTION,
        clave_idempotencia=f'automatic-correction:{proceso_id}',
        codigo_mensaje=CodigoMensajeCorreoEducativo.AUTOMATIC_CORRECTION,
        destinatarios=[solicitud.correo],
        contexto={
            'requirements': sorted(set(requisitos)),
            'reasons': razones_correccion_documental(solicitud),
        },
    )


def crear_correo_continuacion_automatica(*, solicitud, fotografia_id):
    return crear_intencion_correo(
        solicitud=solicitud,
        tipo_evento=TipoEventoCorreoEducativo.AUTOMATIC_CONTINUATION,
        clave_idempotencia=f'automatic-continuation:{fotografia_id}',
        codigo_mensaje=CodigoMensajeCorreoEducativo.AUTOMATIC_CONTINUATION,
        destinatarios=[solicitud.correo],
        contexto={},
    )


def crear_correo_invitacion(
    *,
    entrega,
    tipo_evento=None,
    clave_idempotencia=None,
):
    tipo = tipo_evento or (
        TipoEventoCorreoEducativo.INITIAL_INVITATION
        if entrega.origen == 'INITIAL'
        else TipoEventoCorreoEducativo.INVITATION_REISSUE
    )
    return crear_intencion_correo(
        solicitud=entrega.solicitud,
        tipo_evento=tipo,
        clave_idempotencia=(
            clave_idempotencia or f'invitation-delivery:{entrega.pk}'
        ),
        codigo_mensaje=CodigoMensajeCorreoEducativo.INVITATION,
        destinatarios=[entrega.solicitud.correo],
        entrega_invitacion=entrega,
    )


def crear_correo_nueva_solicitud_interna(*, solicitud, destinatarios):
    return crear_intencion_correo(
        solicitud=solicitud,
        tipo_evento=TipoEventoCorreoEducativo.NEW_APPLICATION_INTERNAL,
        clave_idempotencia=f'new-application-internal:{solicitud.pk}',
        codigo_mensaje=CodigoMensajeCorreoEducativo.NEW_APPLICATION_INTERNAL,
        destinatarios=destinatarios,
    )


def programar_notificacion_nueva_solicitud_interna(*, solicitud):
    destinatarios = getattr(
        settings,
        'EDUCATIONAL_OPERATIONS_NOTIFICATION_EMAILS',
        (),
    )
    if not destinatarios:
        logger.info(
            'Notificacion interna educativa omitida: solicitud_id=%s '
            'codigo=NO_INTERNAL_RECIPIENTS',
            solicitud.pk,
        )
        return None, False
    try:
        return crear_correo_nueva_solicitud_interna(
            solicitud=solicitud,
            destinatarios=destinatarios,
        )
    except (ValidationError, ImproperlyConfigured):
        logger.warning(
            'Notificacion interna educativa omitida: solicitud_id=%s '
            'codigo=INVALID_INTERNAL_RECIPIENTS',
            solicitud.pk,
        )
        return None, False


def crear_correo_captura(*, enlace):
    return crear_intencion_correo(
        solicitud=enlace.solicitud,
        tipo_evento=TipoEventoCorreoEducativo.MOBILE_CAPTURE_LINK,
        clave_idempotencia=f'mobile-capture:{enlace.pk}',
        codigo_mensaje=CodigoMensajeCorreoEducativo.MOBILE_CAPTURE,
        destinatarios=[enlace.solicitud.correo],
        enlace_captura=enlace,
    )


def _lease_seconds():
    return settings.FINANCIACION_EDUCATIVA_EMAIL_OUTBOX_LEASE_SECONDS


def _backoff(intentos):
    base = settings.FINANCIACION_EDUCATIVA_EMAIL_OUTBOX_BACKOFF_BASE_SECONDS
    maximo = settings.FINANCIACION_EDUCATIVA_EMAIL_OUTBOX_BACKOFF_MAX_SECONDS
    return min(base * (2 ** max(intentos - 1, 0)), maximo)


def filtro_pausa_breb():
    originales_pago = OutboxCorreoEducativo.objects.filter(codigo_mensaje__in=CODIGOS_PAGO).values('pk')
    return Q(codigo_mensaje__in=CODIGOS_PAGO) | Q(correo_origen_id__in=originales_pago)


@transaction.atomic
def reclamar_correo_pendiente(*, aviso_plan_id=None):
    avisos_plan_habilitados = settings.FINANCIACION_EDUCATIVA_CONTRACTUAL_PLAN_EMAILS_ENABLED
    if aviso_plan_id is not None and not avisos_plan_habilitados:
        return None
    ahora = timezone.now()
    queryset = OutboxCorreoEducativo.objects.filter(
        estado__in=ESTADOS_RECLAMABLES,
        proxima_ejecucion_en__lte=ahora,
    ).order_by('proxima_ejecucion_en', 'creada_en')
    if not settings.FINANCIACION_EDUCATIVA_BREB_PAYMENT_EMAILS_ENABLED:
        # Subquery avoids a nullable join in the FOR UPDATE claim.
        queryset = queryset.exclude(filtro_pausa_breb())
    if aviso_plan_id is not None:
        queryset = queryset.filter(pk=aviso_plan_id, codigo_mensaje=CODIGO_PLAN)
    elif not avisos_plan_habilitados:
        queryset = queryset.exclude(codigo_mensaje=CODIGO_PLAN)
    queryset = (
        queryset.select_for_update(skip_locked=True)
        if connection.features.has_select_for_update_skip_locked
        else queryset.select_for_update()
    )
    outbox = queryset.first()
    if not outbox:
        return None
    if outbox.intentos >= outbox.maximo_intentos:
        outbox.estado = EstadoOutboxCorreoEducativo.FAILED
        outbox.codigo_ultimo_error = 'MAX_ATTEMPTS_EXCEEDED'
        outbox.save(update_fields=['estado', 'codigo_ultimo_error', 'actualizada_en'])
        return None
    outbox.estado = EstadoOutboxCorreoEducativo.SENDING
    outbox.intentos += 1
    outbox.ultimo_intento_en = ahora
    outbox.lease_id = uuid.uuid4()
    outbox.lease_vence_en = ahora + timedelta(seconds=_lease_seconds())
    outbox.codigo_ultimo_error = ''
    outbox.save()
    return outbox


def _invocar_backend(backend, *, message_id, **kwargs):
    firma = inspect.signature(backend.deliver)
    acepta_kwargs = any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in firma.parameters.values()
    )
    if 'message_id' in firma.parameters or acepta_kwargs:
        kwargs['message_id'] = message_id
    if not acepta_kwargs:
        kwargs = {
            nombre: valor
            for nombre, valor in kwargs.items()
            if nombre in firma.parameters
        }
    return backend.deliver(**kwargs)


@transaction.atomic
def _preparar_enlace_personal(*, outbox_id, lease_id):
    outbox = (
        OutboxCorreoEducativo.objects.select_for_update(of=('self',))
        .select_related(
            'entrega_invitacion__invitacion',
            'entrega_invitacion__solicitud',
            'enlace_captura__solicitud',
        )
        .get(pk=outbox_id)
    )
    if outbox.estado != EstadoOutboxCorreoEducativo.SENDING or outbox.lease_id != lease_id:
        raise EntregaCorreoNoIniciada()
    if outbox.codigo_mensaje == CodigoMensajeCorreoEducativo.INVITATION:
        from financiacion_educativa.services.invitaciones import (
            emitir_invitacion_continuacion,
        )
        entrega = EntregaInvitacionContinuacion.objects.select_for_update().get(
            pk=outbox.entrega_invitacion_id
        )
        solicitud = SolicitudFinanciacionEducativa.objects.select_for_update().get(
            pk=entrega.solicitud_id
        )
        if (
            solicitud.estado
            != EstadoSolicitudFinanciacion.PENDING_USER_REGISTRATION
            or solicitud.usuario_id
            or entrega.invitacion.estado
            != EstadoInvitacionContinuacion.ACTIVE
        ):
            raise EntregaInvitacionNoElegible()
        if entrega.estado in {
            EstadoEntregaInvitacion.SENT,
            EstadoEntregaInvitacion.CANCELLED,
            EstadoEntregaInvitacion.SUPERSEDED,
        } or EntregaInvitacionContinuacion.objects.filter(
            reemplaza_a=entrega,
        ).exists():
            raise ValidationError(
                'La entrega de invitacion ya no es utilizable.'
            )
        emitida = emitir_invitacion_continuacion(
            solicitud=entrega.solicitud,
            actor=entrega.creada_por,
        )
        entrega.invitacion = emitida.invitacion
        entrega.estado = EstadoEntregaInvitacion.SENDING
        entrega.intentos += 1
        entrega.iniciada_en = timezone.now()
        entrega.codigo_ultimo_error = ''
        entrega.save()
        from financiacion_educativa.services.invitaciones import (
            registrar_evento_invitacion,
        )
        metadata = {'delivery_id': str(entrega.pk), 'channel': entrega.canal}
        registrar_evento_invitacion(
            emitida.invitacion,
            TipoEventoInvitacion.DELIVERY_SCHEDULED,
            actor=entrega.creada_por,
            metadata=metadata,
        )
        registrar_evento_invitacion(
            emitida.invitacion,
            TipoEventoInvitacion.DELIVERY_STARTED,
            actor=entrega.creada_por,
            metadata={'delivery_id': str(entrega.pk)},
        )
        return emitida.url, emitida.invitacion.vence_en
    if outbox.codigo_mensaje == CodigoMensajeCorreoEducativo.MOBILE_CAPTURE:
        from financiacion_educativa.services.captura_movil import (
            _construir_url,
            _duracion,
            _registrar_evento,
            calcular_hash_token,
        )
        enlace = EnlaceCapturaMovil.objects.select_for_update().get(
            pk=outbox.enlace_captura_id
        )
        if enlace.estado == EstadoEnlaceCapturaMovil.CONSUMED or (
            EnlaceCapturaMovil.objects.filter(
                solicitud_id=enlace.solicitud_id,
                persona=enlace.persona,
                creada_en__gt=enlace.creada_en,
            ).exists()
        ):
            raise ValidationError(
                'El enlace de captura ya no es utilizable.'
            )
        token = secrets.token_urlsafe(48)
        enlace.token_hash = calcular_hash_token(token)
        enlace.vence_en = timezone.now() + _duracion()
        enlace.estado = EstadoEnlaceCapturaMovil.ACTIVE
        enlace.estado_entrega = EstadoEntregaCapturaMovil.SENDING
        enlace.intentos_entrega += 1
        enlace.entrega_iniciada_en = timezone.now()
        enlace.codigo_ultimo_error = ''
        enlace.save()
        _registrar_evento(enlace, TipoEventoEnlaceCapturaMovil.DELIVERY_STARTED)
        return _construir_url(token), enlace.vence_en
    return None, None


def _construir_mensaje(outbox, connection_mail):
    if outbox.codigo_mensaje == CODIGO_PLAN:
        from financiacion_educativa.services.correo_plan_contractual import construir_correo_plan
        mensaje = construir_correo_plan(outbox=outbox, connection=connection_mail)
    elif outbox.codigo_mensaje in CODIGOS_PAGO:
        from financiacion_educativa.services.correos_pagos import construir_correo_pago
        mensaje = construir_correo_pago(outbox=outbox, connection=connection_mail)
    elif outbox.codigo_mensaje in CODIGOS_COPIA:
        original = outbox.correo_origen
        mensaje = construir_correo_copia_educativa(
            recipients=outbox.destinatarios,
            clase=(
                'AUDIT'
                if outbox.codigo_mensaje == CodigoMensajeCorreoEducativo.AUDIT_COPY
                else 'INSTITUTIONAL'
            ),
            comunicacion=original.get_tipo_evento_display(),
            asunto_original=_asunto_original(original),
            referencia_externa=outbox.solicitud.referencia_externa,
            institucion=outbox.solicitud.institucion.razon_social,
            programa=outbox.solicitud.institucion.nombre_comercial,
            curso=outbox.solicitud.nombre_curso,
            destinatario_original=original.destinatarios[0],
            enviada_en=original.enviada_en,
            connection=connection_mail,
        )
    elif outbox.codigo_mensaje == CodigoMensajeCorreoEducativo.DOSSIER_RECEIVED:
        mensaje = construir_correo_expediente_recibido(
            solicitud=outbox.solicitud,
            recipient=outbox.destinatarios[0],
            referencia_externa=outbox.solicitud.referencia_externa,
            program_name=outbox.solicitud.institucion.nombre_comercial,
            course_name=outbox.solicitud.nombre_curso,
            connection=connection_mail,
        )
    elif outbox.codigo_mensaje == CodigoMensajeCorreoEducativo.REVIEW_DECISION:
        mensaje = construir_correo_decision_educativa(
            recipient=outbox.destinatarios[0],
            decision=outbox.decision,
            connection=connection_mail,
        )
    elif outbox.codigo_mensaje == CodigoMensajeCorreoEducativo.AUTOMATIC_CORRECTION:
        mensaje = construir_correo_correccion_automatica(
            solicitud=outbox.solicitud,
            recipient=outbox.destinatarios[0],
            requisitos=outbox.contexto.get('requirements', []),
            razones=outbox.contexto.get('reasons', {}),
            connection=connection_mail,
        )
    elif outbox.codigo_mensaje == CodigoMensajeCorreoEducativo.AUTOMATIC_CONTINUATION:
        mensaje = construir_correo_continuacion_automatica(
            solicitud=outbox.solicitud,
            recipient=outbox.destinatarios[0],
            connection=connection_mail,
        )
    elif (
        outbox.codigo_mensaje
        == CodigoMensajeCorreoEducativo.NEW_APPLICATION_INTERNAL
    ):
        mensaje = construir_correo_nueva_solicitud_interna(
            solicitud=outbox.solicitud,
            recipients=outbox.destinatarios,
            connection=connection_mail,
        )
    else:
        raise ValidationError('El mensaje requiere un enlace personal.')
    mensaje.extra_headers['Message-ID'] = outbox.message_id
    return mensaje


def _entregar(outbox, lease_id):
    if SolicitudFinanciacionEducativa.objects.filter(pk=outbox.solicitud_id, estado=EstadoSolicitudFinanciacion.CANCELLED).exists():
        raise CorreoSolicitudCancelada()
    if outbox.codigo_mensaje == CODIGO_PLAN:
        from financiacion_educativa.services.notificaciones_plan_contractual import entregar_aviso_plan
        return entregar_aviso_plan(outbox, lease_id, lambda: _enviar_mensaje_smtp(outbox))
    if outbox.codigo_mensaje in CODIGOS_PAGO:
        from financiacion_educativa.services.notificaciones_pagos import entregar_aviso_pago
        return entregar_aviso_pago(outbox, lease_id, lambda reporte: _enviar_mensaje_smtp(outbox, reporte=reporte))
    if outbox.correo_origen_id and outbox.correo_origen.codigo_mensaje in CODIGOS_PAGO:
        from financiacion_educativa.services.notificaciones_pagos import NotificacionesPagoDeshabilitadas
        if not settings.FINANCIACION_EDUCATIVA_BREB_PAYMENT_EMAILS_ENABLED:
            raise NotificacionesPagoDeshabilitadas()
    if outbox.codigo_mensaje in {
        CodigoMensajeCorreoEducativo.INVITATION,
        CodigoMensajeCorreoEducativo.MOBILE_CAPTURE,
    }:
        url, vence_en = _preparar_enlace_personal(
            outbox_id=outbox.pk,
            lease_id=lease_id,
        )
        if outbox.codigo_mensaje == CodigoMensajeCorreoEducativo.INVITATION:
            from financiacion_educativa.services.entrega_invitaciones import _delivery_backend
        else:
            from financiacion_educativa.services.captura_movil import _delivery_backend
        return _invocar_backend(
            _delivery_backend(),
            recipient=outbox.destinatarios[0],
            continuation_url=url,
            expires_at=vence_en,
            email_context={
                'logos_institucionales': logos_correo_de_solicitud(outbox.solicitud),
                'event_type': outbox.tipo_evento,
                'first_name': (
                    str(outbox.solicitud.nombres or '').strip().split(' ')[0]
                ),
                'program_name': outbox.solicitud.institucion.nombre_comercial,
                'course_name': outbox.solicitud.nombre_curso,
                'reference': outbox.solicitud.referencia_externa,
            },
            message_id=outbox.message_id,
        )
    return _enviar_mensaje_smtp(outbox)


def _enviar_mensaje_smtp(outbox, reporte=None):
    if reporte is not None:
        outbox.reporte_recaudo = reporte
    if settings.EMAIL_BACKEND in SMTP_BACKENDS:
        validar_configuracion_smtp()
    elif not settings.DEBUG:
        raise ConfiguracionSMTPInvalida('El outbox educativo requiere SMTP.')
    mail_connection = get_connection(timeout=max(1, int(settings.EMAIL_TIMEOUT)))
    mensaje = _construir_mensaje(outbox, mail_connection)
    if mensaje.send(fail_silently=False) != 1:
        raise EntregaCorreoAmbigua()


def _clasificar_error(error):
    codigo = getattr(error, 'codigo', '')
    if codigo in {'PAYMENT_NOTICE_SUPERSEDED', 'PLAN_NOTICE_SUPERSEDED', 'APPLICATION_CANCELLED'}:
        return codigo, EstadoOutboxCorreoEducativo.SUPERSEDED
    if codigo:
        if codigo in CODIGOS_TEMPORALES:
            return codigo, EstadoOutboxCorreoEducativo.RETRYING
        if codigo in CODIGOS_PERMANENTES:
            return codigo, EstadoOutboxCorreoEducativo.FAILED
        return codigo, EstadoOutboxCorreoEducativo.AMBIGUOUS
    if isinstance(error, ConfiguracionSMTPInvalida):
        return 'SMTP_CONFIGURATION_ERROR', EstadoOutboxCorreoEducativo.FAILED
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return 'SMTP_AUTHENTICATION_ERROR', EstadoOutboxCorreoEducativo.FAILED
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        codigos = [
            int(detalle[0])
            for detalle in error.recipients.values()
            if isinstance(detalle, (tuple, list)) and detalle
        ]
        if codigos and all(400 <= codigo < 500 for codigo in codigos):
            return 'SMTP_TEMPORARY_ERROR', EstadoOutboxCorreoEducativo.RETRYING
        if codigos and all(500 <= codigo < 600 for codigo in codigos):
            return 'SMTP_RECIPIENT_REFUSED', EstadoOutboxCorreoEducativo.FAILED
        return 'SMTP_DELIVERY_AMBIGUOUS', EstadoOutboxCorreoEducativo.AMBIGUOUS
    if isinstance(error, smtplib.SMTPResponseException):
        if 400 <= int(error.smtp_code) < 500:
            return 'SMTP_TEMPORARY_ERROR', EstadoOutboxCorreoEducativo.RETRYING
        if 500 <= int(error.smtp_code) < 600:
            return 'SMTP_PERMANENT_ERROR', EstadoOutboxCorreoEducativo.FAILED
        return 'SMTP_DELIVERY_AMBIGUOUS', EstadoOutboxCorreoEducativo.AMBIGUOUS
    if isinstance(error, smtplib.SMTPConnectError):
        return 'SMTP_CONNECT_ERROR', EstadoOutboxCorreoEducativo.RETRYING
    if isinstance(error, (socket.timeout, TimeoutError, smtplib.SMTPServerDisconnected)):
        return 'SMTP_DELIVERY_AMBIGUOUS', EstadoOutboxCorreoEducativo.AMBIGUOUS
    if isinstance(error, (ValidationError, ImproperlyConfigured)):
        return 'MESSAGE_CONTEXT_INVALID', EstadoOutboxCorreoEducativo.FAILED
    if isinstance(error, (ConnectionRefusedError, ConnectionError)):
        return 'SMTP_CONNECT_ERROR', EstadoOutboxCorreoEducativo.RETRYING
    return 'SMTP_DELIVERY_AMBIGUOUS', EstadoOutboxCorreoEducativo.AMBIGUOUS


@transaction.atomic
def _finalizar(*, outbox_id, lease_id, estado, codigo=''):
    outbox = OutboxCorreoEducativo.objects.select_for_update().get(pk=outbox_id)
    if outbox.estado != EstadoOutboxCorreoEducativo.SENDING or outbox.lease_id != lease_id:
        return outbox
    ahora = timezone.now()
    if estado == EstadoOutboxCorreoEducativo.RETRYING and outbox.intentos >= outbox.maximo_intentos:
        estado = EstadoOutboxCorreoEducativo.FAILED
        codigo = 'MAX_ATTEMPTS_EXCEEDED'
    outbox.estado = estado
    outbox.codigo_ultimo_error = str(codigo or '')[:60]
    outbox.lease_id = None
    outbox.lease_vence_en = None
    if estado == EstadoOutboxCorreoEducativo.SENT:
        outbox.enviada_en = ahora
    elif estado == EstadoOutboxCorreoEducativo.RETRYING:
        outbox.proxima_ejecucion_en = ahora + timedelta(seconds=_backoff(outbox.intentos))
    outbox.save()
    _sincronizar_legado(outbox)
    if estado == EstadoOutboxCorreoEducativo.SENT:
        _programar_copias_post_envio(outbox)
    return outbox


def _sincronizar_legado(outbox):
    if outbox.entrega_invitacion_id:
        entrega = outbox.entrega_invitacion
        if entrega.estado in {
            EstadoEntregaInvitacion.CANCELLED,
            EstadoEntregaInvitacion.SUPERSEDED,
        }:
            return
        if outbox.estado == EstadoOutboxCorreoEducativo.SENT:
            entrega.estado = EstadoEntregaInvitacion.SENT
            entrega.enviada_en = outbox.enviada_en
            tipo = TipoEventoInvitacion.DELIVERY_SENT
        elif outbox.estado in {EstadoOutboxCorreoEducativo.FAILED, EstadoOutboxCorreoEducativo.AMBIGUOUS}:
            entrega.estado = EstadoEntregaInvitacion.FAILED
            entrega.fallida_en = timezone.now()
            entrega.invitacion.estado = EstadoInvitacionContinuacion.REVOKED
            entrega.invitacion.save(update_fields=['estado', 'actualizada_en'])
            tipo = TipoEventoInvitacion.DELIVERY_FAILED
        else:
            return
        entrega.codigo_ultimo_error = outbox.codigo_ultimo_error
        entrega.save()
        from financiacion_educativa.services.invitaciones import registrar_evento_invitacion
        registrar_evento_invitacion(
            entrega.invitacion,
            tipo,
            metadata={'delivery_id': str(entrega.pk), 'error_code': outbox.codigo_ultimo_error},
        )
    if outbox.enlace_captura_id:
        enlace = outbox.enlace_captura
        if outbox.estado == EstadoOutboxCorreoEducativo.SENT:
            enlace.estado_entrega = EstadoEntregaCapturaMovil.SENT
            enlace.enviada_en = outbox.enviada_en
            tipo = TipoEventoEnlaceCapturaMovil.DELIVERY_SENT
        elif outbox.estado in {EstadoOutboxCorreoEducativo.FAILED, EstadoOutboxCorreoEducativo.AMBIGUOUS}:
            enlace.estado_entrega = EstadoEntregaCapturaMovil.FAILED
            enlace.estado = EstadoEnlaceCapturaMovil.REVOKED
            enlace.revocada_en = timezone.now()
            enlace.fallida_en = timezone.now()
            tipo = TipoEventoEnlaceCapturaMovil.DELIVERY_FAILED
        else:
            return
        enlace.codigo_ultimo_error = outbox.codigo_ultimo_error
        enlace.save()
        from financiacion_educativa.services.captura_movil import _registrar_evento
        _registrar_evento(enlace, tipo, metadata={'error_code': outbox.codigo_ultimo_error})
    if outbox.decision_id:
        EntregaCorreoEstadoSolicitud.objects.filter(decision_id=outbox.decision_id).update(
            estado=(
                'SENT' if outbox.estado == EstadoOutboxCorreoEducativo.SENT else 'FAILED'
            ),
            intentos=outbox.intentos,
            enviada_en=outbox.enviada_en,
            fallida_en=(
                timezone.now()
                if outbox.estado in {EstadoOutboxCorreoEducativo.FAILED, EstadoOutboxCorreoEducativo.AMBIGUOUS}
                else None
            ),
            codigo_ultimo_error=outbox.codigo_ultimo_error,
        )


def procesar_siguiente_correo(*, aviso_plan_id=None):
    outbox = reclamar_correo_pendiente(aviso_plan_id=aviso_plan_id)
    if not outbox:
        return ResultadoProcesoOutbox(procesado=False)
    lease_id = outbox.lease_id
    try:
        _entregar(outbox, lease_id)
        estado = EstadoOutboxCorreoEducativo.SENT
        codigo = ''
    except Exception as error:
        codigo, estado = _clasificar_error(error)
        registrar_log = logger.info if estado == EstadoOutboxCorreoEducativo.SUPERSEDED else logger.warning
        registrar_log(
            'Resultado controlado del outbox educativo: outbox_id=%s tipo=%s '
            'codigo=%s clase=%s',
            outbox.pk,
            outbox.tipo_evento,
            codigo,
            error.__class__.__name__,
        )
    actualizado = _finalizar(
        outbox_id=outbox.pk,
        lease_id=lease_id,
        estado=estado,
        codigo=codigo,
    )
    return ResultadoProcesoOutbox(
        procesado=True,
        outbox_id=actualizado.pk,
        estado=actualizado.estado,
        codigo=actualizado.codigo_ultimo_error,
    )


@transaction.atomic
def recuperar_leases_outbox(*, dry_run=False, solicitud_id=None, outbox_id=None):
    queryset = OutboxCorreoEducativo.objects.select_for_update().filter(
        estado=EstadoOutboxCorreoEducativo.SENDING,
        lease_vence_en__lte=timezone.now(),
    )
    if solicitud_id:
        queryset = queryset.filter(solicitud_id=solicitud_id)
    if outbox_id:
        queryset = queryset.filter(pk=outbox_id)
    registros = list(queryset)
    if dry_run:
        transaction.set_rollback(True)
        return len(registros)
    for outbox in registros:
        lease_id = outbox.lease_id
        _finalizar(
            outbox_id=outbox.pk,
            lease_id=lease_id,
            estado=EstadoOutboxCorreoEducativo.AMBIGUOUS,
            codigo='LEASE_EXPIRED_DELIVERY_AMBIGUOUS',
        )
    return len(registros)


@transaction.atomic
def reintentar_fallidos(*, dry_run=False, solicitud_id=None, outbox_id=None):
    queryset = OutboxCorreoEducativo.objects.select_for_update().filter(
        estado=EstadoOutboxCorreoEducativo.FAILED,
    )
    if solicitud_id:
        queryset = queryset.filter(solicitud_id=solicitud_id)
    if outbox_id:
        queryset = queryset.filter(pk=outbox_id)
    registros = []
    for registro in queryset:
        if registro.codigo_mensaje in CODIGOS_PAGO:
            from .notificaciones_pagos import AvisoPagoSustituido, destinatario_verificado, validar_vigencia
            # Never revive earlier bank confirmations or compensated postings.
            ingreso = getattr(registro.reporte_recaudo, 'conciliacion', None)
            if ingreso and ingreso.movimientos_libro.exists():
                try:
                    validar_vigencia(registro, registro.reporte_recaudo)
                except (AvisoPagoSustituido, ValidationError):
                    continue
            correo = destinatario_verificado(registro.solicitud)
            if not correo or (registro.destinatarios and registro.destinatarios != [correo]):
                continue
            # Persist the verified snapshot before SMTP, including ambiguous outcomes.
            registro.destinatarios = [correo]
        registros.append(registro)
    if dry_run:
        transaction.set_rollback(True)
        return len(registros)
    for outbox in registros:
        outbox.estado = EstadoOutboxCorreoEducativo.RETRYING
        outbox.intentos = 0
        outbox.proxima_ejecucion_en = timezone.now()
        outbox.codigo_ultimo_error = ''
        outbox.save()
    return len(registros)


@transaction.atomic
def resolver_ambiguos(*, resolucion, dry_run=False, solicitud_id=None, outbox_id=None):
    if resolucion not in {'SENT', 'FAILED', 'RETRYING'}:
        raise ValidationError('La resolucion ambigua no es valida.')
    queryset = OutboxCorreoEducativo.objects.select_for_update().filter(
        estado=EstadoOutboxCorreoEducativo.AMBIGUOUS,
    )
    if solicitud_id:
        queryset = queryset.filter(solicitud_id=solicitud_id)
    if outbox_id:
        queryset = queryset.filter(pk=outbox_id)
    registros = list(queryset)
    if dry_run:
        transaction.set_rollback(True)
        return len(registros)
    for outbox in registros:
        outbox.estado = resolucion
        outbox.codigo_ultimo_error = f'AMBIGUOUS_RESOLVED_{resolucion}'
        outbox.lease_id = None
        outbox.lease_vence_en = None
        if resolucion == 'SENT':
            outbox.enviada_en = timezone.now()
        elif resolucion == 'RETRYING':
            outbox.intentos = 0
            outbox.proxima_ejecucion_en = timezone.now()
        outbox.save()
        _sincronizar_legado(outbox)
        if resolucion == 'SENT':
            _programar_copias_post_envio(outbox)
    return len(registros)


def conteos_outbox(*, solicitud_id=None, outbox_id=None):
    queryset = OutboxCorreoEducativo.objects.all()
    if solicitud_id:
        queryset = queryset.filter(solicitud_id=solicitud_id)
    if outbox_id:
        queryset = queryset.filter(pk=outbox_id)
    return dict(queryset.values_list('estado').annotate(total=Count('id')))
