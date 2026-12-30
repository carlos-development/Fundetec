"""Contexto transportable sin guardar filtros en la sesión ni aceptar URLs de retorno."""
from django.core import signing
from django.shortcuts import redirect
from django.urls import reverse

NS = 'financiacion_educativa_web:operaciones:'
CENTRO = 'centro-financiero'
ORIGENES = (CENTRO, 'recaudos', 'tablero-recaudos')
CAMPOS = ('desde', 'hasta', 'institucion', 'vista', 'tab', 'q', 'page', 'detalle', 'bloque',
          'programas', 'estado', 'registrar', 'buscar', 'p')
FIRMA = 'operaciones.centro.v1'


def leer(request):
    token = request.GET.get('cf', '')
    if token and len(token) <= 4096:
        try:
            actor, ruta, filtros = signing.loads(token, salt=FIRMA)
        except signing.BadSignature:
            pass
        else:
            if actor == str(request.user.pk) and ruta in ORIGENES:
                return token, ruta, filtros
    return '', CENTRO, {}


def navegacion(request):
    from .centro import SECCIONES

    nombre = request.resolver_match.url_name
    token, origen, filtros = leer(request)
    volver = reverse(NS + origen, query=filtros)
    if nombre in ORIGENES:
        datos = {k: request.GET[k][:100] for k in CAMPOS if request.GET.get(k)}
        if nombre in (CENTRO, 'tablero-recaudos'):
            filtros = datos
        token = signing.dumps((str(request.user.pk), nombre, datos), salt=FIRMA, compress=True)
    vista = filtros.get('vista', 'resumen')
    if nombre == 'tablero-recaudos':
        vista = datos.get('vista', 'reparto')
    elif nombre != CENTRO:
        vista = 'bandejas' if nombre == 'recaudos' else 'movimientos'
    politicas = nombre in ('politicas-libro', 'control-piloto-libro', 'alcances-libro', 'politica-detalle')
    if politicas:
        vista = None
    periodo = {k: filtros[k] for k in ('desde', 'hasta', 'institucion') if k in filtros}
    return {
        'token': token, 'sufijo': '?cf=' + token if token else '',
        'volver': volver, 'secciones': SECCIONES, 'vista': vista,
        'politicas': politicas, 'centro': reverse(NS + CENTRO, query=periodo),
        'etiqueta': 'Volver al movimiento' if 'detalle' in filtros else {
            'recaudos': 'Volver a reportes', 'tablero-recaudos': 'Volver al tablero',
        }.get(origen, 'Volver al centro financiero'),
    }


def redirigir(request, destino, **kwargs):
    response = redirect(destino, **kwargs)
    token, _, _ = leer(request)
    if token:
        response['Location'] += '?cf=' + token
    return response
