from datetime import date
from urllib.parse import urlsplit

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse

from .notificaciones_pagos import movimiento_aviso
from .correos import ConfiguracionSMTPInvalida, obtener_email_logo_url
from financiacion_educativa.services.marca_institucional import logos_correo_de_solicitud
from financiacion_educativa.templatetags.recaudo_format import cop_recaudo


PRESENTACIONES_PAGO = {
    'BREB_REPORT_RECEIVED': {
        'titulo': 'Recibimos tu reporte',
        'mensaje': 'Recibimos tu reporte y est\u00e1 pendiente de revisi\u00f3n.',
        'etiqueta': 'Importe reportado',
        'nota': 'Este aviso no confirma el ingreso en el banco ni la aplicaci\u00f3n a una cuota.',
    },
    'BREB_INCOME_CONFIRMED': {
        'titulo': 'Ingreso confirmado en banco',
        'mensaje': 'Confirmamos el ingreso en el banco. Todav\u00eda no se ha aplicado a una cuota.',
        'etiqueta': 'Importe recibido',
        'nota': 'La confirmaci\u00f3n bancaria no equivale a una cuota pagada. No necesitas volver a transferir por esta espera.',
    },
    'BREB_PAYMENT_APPLIED': {
        'titulo': 'Pago aplicado a tu cuota',
        'mensaje': 'Aplicamos el pago a la cuota indicada.',
        'etiqueta': 'Importe aplicado',
        'nota': 'Esta confirmaci\u00f3n corresponde a la cuota indicada; no es una declaraci\u00f3n de deuda cancelada ni paz y salvo.',
    },
}


def _cuotas(movimiento):
    # El motor puede reproyectar sin una FK de cuota. La fecha identifica
    # cada fila dentro de la versión inmediatamente anterior al asiento.
    original = movimiento.compensa if movimiento.compensa_id else movimiento
    lineas = original.lineas.exclude(concepto='UNALLOCATED')
    if original.tipo in ('PRINCIPAL', 'PAYOFF'):
        lineas = lineas.filter(concepto='INTEREST')
    periodos = set(lineas.values_list('referencia_periodo', flat=True))
    pendientes = {fila['fecha'] for fila in original.estado_despues['plan']}
    for fila in original.estado_antes['plan']:
        if original.estado_despues['plan'] and fila['fecha'] not in periodos:
            continue
        if movimiento.compensa_id:
            estado = 'Aplicación revertida'
        elif original.tipo == 'PRINCIPAL' and original.estado_despues['plan']:
            estado = 'Intereses causados cubiertos'
        elif fila['fecha'] in pendientes:
            estado = 'Abono parcial'
        else:
            estado = 'Cubierta'
        yield f"Cuota {fila['numero']} · {date.fromisoformat(fila['fecha']):%d/%m/%Y}", estado


def _evento(movimiento, cuotas):
    if movimiento.compensa_id:
        return 'Corrección de pago', 'Revertimos la aplicación indicada. Esto no implica una devolución bancaria.'
    if not movimiento.estado_despues['plan']:
        return 'Liquidación completa', 'El movimiento cubrió el saldo de la financiación.'
    if movimiento.tipo == 'PRINCIPAL':
        return 'Abono extraordinario a capital', 'Redujimos el capital pendiente y actualizamos el plan.'
    if len(cuotas) > 1:
        return 'Pago aplicado a varias cuotas', 'Consulta cuánto se aplicó y qué cuotas quedaron cubiertas.'
    if cuotas and cuotas[0][1] == 'Cubierta':
        return 'Cuota cubierta', 'Con este pago completaste la cuota indicada.'
    return 'Abono parcial aplicado', 'Este abono dejó una parte de la cuota pendiente.'


def presentacion_pago(outbox):
    movimiento = movimiento_aviso(outbox)
    if not movimiento:
        return PRESENTACIONES_PAGO[outbox.codigo_mensaje]
    cuotas = list(_cuotas(movimiento))
    titulo, mensaje = _evento(movimiento, cuotas)
    return dict(titulo=titulo, mensaje=mensaje, movimiento=movimiento, cuotas=cuotas,
        etiqueta='Importe revertido' if movimiento.compensa_id else 'Importe aplicado',
        nota='Consulta el estado actualizado en Mis pagos. Este aviso no es un paz y salvo.')


def _detalle_libro(movimiento, cuotas):
    from .libro_pagos import estado_libro, resumen_ingresos, saldo_cuota
    from financiacion_educativa.models_recaudos import ConciliacionRecaudoEducativo

    ingreso = ConciliacionRecaudoEducativo.objects.filter(pk=movimiento.ingreso_id)
    disponible = resumen_ingresos(ingreso)['sin_destino']
    plan = estado_libro(movimiento.fotografia)['plan']
    datos = [
        ('Fecha bancaria del ingreso', movimiento.fecha_bancaria.strftime('%d/%m/%Y')),
        ('Capital', cop_recaudo(movimiento.capital)),
        ('Intereses', cop_recaudo(movimiento.intereses)),
        *cuotas,
    ]
    actual = [('Disponible sin aplicar de este ingreso', cop_recaudo(disponible))]
    if plan:
        fila = plan[0]
        actual.extend([
            (f"Próxima cuota pendiente · {fila['numero']}", cop_recaudo(saldo_cuota(fila))),
            ('Vencimiento', date.fromisoformat(fila['fecha']).strftime('%d/%m/%Y')),
        ])
    else:
        actual.append(('Cuotas pendientes', 'Ninguna'))
    base = str(settings.BRAND_PUBLIC_BASE_URL).rstrip('/')
    url = urlsplit(base)
    if (url.scheme != 'https' or not url.hostname or url.username or url.password
            or url.query or url.fragment or url.path):
        raise ConfiguracionSMTPInvalida('El portal de pagos requiere una base HTTPS.')
    portal = base + reverse('financiacion_educativa_web:pagos', args=[movimiento.fotografia.solicitud_id])
    return dict(grupos=[('Al registrar el movimiento', datos), ('Al enviar este aviso', actual)], portal_url=portal)


def construir_correo_pago(*, outbox, connection=None):
    reporte = outbox.reporte_recaudo
    codigo = outbox.codigo_mensaje
    ingreso = getattr(reporte, 'conciliacion', None)
    aplicacion = getattr(ingreso, 'aplicacion', None) if ingreso else None
    contexto = dict(presentacion_pago(outbox))
    movimiento = contexto.get('movimiento')
    if movimiento:
        importe = movimiento.capital + movimiento.intereses
        contexto.update(_detalle_libro(movimiento, contexto['cuotas']))
    elif codigo == 'BREB_PAYMENT_APPLIED':
        importe = aplicacion.capital_aplicado + aplicacion.interes_aplicado
        contexto['cuota'] = aplicacion.cuota.numero
    else:
        importe = ingreso.monto_recibido if codigo == 'BREB_INCOME_CONFIRMED' else reporte.monto_reportado
    contexto.update({'brand_name': 'Aprobado',
        'referencia': reporte.solicitud.referencia_externa, 'importe': cop_recaudo(importe),
        'logos_institucionales': logos_correo_de_solicitud(reporte.solicitud),
        'email_logo_url': obtener_email_logo_url()})
    mensaje = EmailMultiAlternatives(subject=contexto['titulo'] + ' | Aprobado',
        body=render_to_string('emails/financiacion_educativa/pago_breb.txt', contexto),
        from_email=settings.DEFAULT_FROM_EMAIL, to=outbox.destinatarios, connection=connection)
    mensaje.attach_alternative(render_to_string('emails/financiacion_educativa/pago_breb.html', contexto), 'text/html')
    return mensaje
