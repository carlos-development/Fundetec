from django import template

from .recaudo_format import cop_recaudo

register = template.Library()


@register.filter
def pesos(value):
    return cop_recaudo(value).removesuffix(',00')


@register.filter
def escala(value):
    for unidad, texto in ((1000000, ' M'), (1000, ' mil')):
        if value >= unidad:
            return f'{value / unidad:.1f}'.replace('.0', '').replace('.', ',') + texto
    return pesos(value)


@register.simple_tag(takes_context=True)
def destino(context, **cambios):
    """Conservar solo el contexto navegable. Una nueva bandeja reinicia búsqueda y página."""
    parametros = context['request'].GET.copy()
    campos = {'desde', 'hasta', 'institucion', 'vista', 'tab', 'q', 'page', 'programas', 'estado', 'bloque'}
    if context.get('regresar'):
        campos.add('cf')
    if 'vista' in cambios:
        campos -= {'tab', 'q', 'page', 'programas', 'bloque', 'estado'}
    elif 'tab' in cambios:
        campos -= {'page', 'programas'}
    for clave in list(parametros):
        if clave not in campos:
            del parametros[clave]
    for clave, valor in cambios.items():
        if valor:
            parametros[clave] = str(valor)
        else:
            parametros.pop(clave, None)
    return '?' + parametros.urlencode()


@register.inclusion_tag('financiacion_educativa/centro/icono.html')
def icono(nombre):
    return {'icono': nombre}


@register.simple_tag(takes_context=True)
def contexto_centro(context):
    from financiacion_educativa.dashboards.operaciones.navegacion_financiera import navegacion
    return navegacion(context['request'])
