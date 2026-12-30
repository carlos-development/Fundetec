from calendar import monthrange

from django.core.paginator import Paginator

from .reparto_intereses import tiene_aplicacion_registrada
from .reporte_recaudos import (
    construir_tablero, detallar_cuotas_aplicadas, filtrar_segmento, parametros_cohorte,
)


def tablero_view(request):
    # La URL histórica también conserva #movimientos y los retornos ya firmados.
    from .centro import centro_view
    return centro_view(request, ruta_tablero=True)


def respaldo_mensual(consulta, convenios, form, numero):
    datos = form.cleaned_data
    listado = filtrar_segmento(consulta, datos['estado'])
    pagina = Paginator(listado.annotate(tiene_aplicacion_registrada=tiene_aplicacion_registrada()).select_related(
        'reporte__solicitud__institucion', 'aplicacion__cuota').order_by(
        '-fecha_efectiva', '-confirmada_en', 'pk'), 25).get_page(numero)
    tablero = construir_tablero(consulta, datos, convenios, visibles={i.pk for i in pagina})
    for mes in tablero['meses']:
        primero = mes['mes']
        ultimo = primero.replace(day=monthrange(primero.year, primero.month)[1])
        mes['inicio_consulta'] = max(datos['desde'], primero)
        mes['fin_consulta'] = min(datos['hasta'], ultimo)
    total_listado = next(i['importe'] for i in tablero['indicadores'] if i['activo'])
    for ingreso in pagina:
        ingreso.recuperacion = tablero['recuperaciones'].get(ingreso.pk)
    detallar_cuotas_aplicadas(pagina, convenios)
    return {
        **tablero, 'pagina': pagina, 'total_listado': total_listado,
        'etiqueta_listado': dict(form.fields['estado'].choices)[datos['estado']],
        'querystring': parametros_cohorte(datos).urlencode(),
    }
