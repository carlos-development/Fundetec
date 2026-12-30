"""Centro financiero. Una instantánea de lectura con accesos a las operaciones existentes."""
import csv
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Case, Exists, F, OuterRef, Q, Subquery, Sum, When
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django.views.decorators.vary import vary_on_headers

from financiacion_educativa.models_recaudos import IntentoEscaneoRecaudo
from financiacion_educativa.models_libro import MovimientoLibroEducativo
from financiacion_educativa.services import aplicacion_cuotas, gobernanza_libro, libro_pagos, recaudos
from financiacion_educativa.web.forms_recaudos import FiltrosTableroRecaudosForm
from financiacion_educativa.web.recaudos import _contexto, _habilitado, _reportes
from .cartera import obligaciones_autorizadas
from .navegacion_financiera import leer, navegacion
from .tablero_recaudos import respaldo_mensual
from .permissions import requiere_permisos_operativos
from .reparto_intereses import Recuperacion, _convenio_aplicable, cargar_convenios, tiene_aplicacion_registrada
from .reporte_recaudos import (
    cohorte_bancaria, construir_tablero, detallar_cuotas_aplicadas, historial_aplicado, instantanea_reparto,
)

SECCIONES = {
    'resumen': ('home', 'Resumen', 'Resumen de recaudos', 'Consulta el dinero recibido, su aplicación y las tareas pendientes.'),
    'movimientos': ('list', 'Movimientos', 'Movimientos', 'Desde el reporte del pagador hasta la aplicación en la obligación.'),
    'bandejas': ('inbox', 'Bandejas', 'Bandejas operativas', 'Revisa los soportes, confirma los ingresos y aplica los saldos disponibles.'),
    'tesoreria': ('chart', 'Tesorería', 'Tesorería', 'Cuadre por fecha bancaria, con aplicaciones y compensaciones netas.'),
    'reparto': ('split', 'Reparto', 'Reparto comercial', 'Atribución del capital y los intereses aplicados según el convenio vigente.'),
}
PENDIENTES = Q(conciliacion=None, rechazo=None, vinculo=None)
FILTROS = {
    'todos': ('Todos', Q()),
    'conciliar': ('Por conciliar', PENDIENTES & Q(seguro=True)),
    'aplicar': ('Por aplicar', Q(dinero_sin_destino__gt=0)),
    'aplicados': ('Aplicados', Q(dinero_aplicado__gt=0)),
    'revision': ('En revisión', PENDIENTES & ~Q(seguro=True)),
    'banco': ('En banco', Q(conciliacion__isnull=False)),
    'reportados': ('Reportados', PENDIENTES),
}


def _estado(r):
    if hasattr(r, 'rechazo'):
        return 'No conciliado', 'review'
    if hasattr(r, 'vinculo'):
        return 'Reporte vinculado', 'report'
    if not hasattr(r, 'conciliacion'):
        if not r.seguro:
            return 'En revisión', 'review'
        return 'Reportado', 'report'
    if not r.dinero_sin_destino:
        return 'Aplicado completamente', 'applied'
    if r.dinero_aplicado:
        return 'Aplicado parcialmente', 'partial'
    if r.compensado:
        return 'Compensado', 'review'
    return 'Disponible para aplicar', 'ready'


def _movimientos(datos):
    # Los reportes sin banco usan la fecha declarada y nunca cuentan como recaudo.
    consulta = _reportes().annotate(
        fecha_centro=Coalesce('conciliacion__fecha_efectiva', 'fecha_declarada'),
        compensado=Exists(MovimientoLibroEducativo.objects.filter(
            ingreso__reporte_id=OuterRef('pk'), tipo='COMPENSATION')),
    ).filter(fecha_centro__range=(datos['desde'], datos['hasta']))
    if datos['institucion']:
        consulta = consulta.filter(solicitud__institucion_id=datos['institucion'])
    ultimo = IntentoEscaneoRecaudo.objects.filter(archivo_id=OuterRef('comprobante_id')).order_by('-numero')
    # Equivalente a ArchivoRecaudoEducativo.estado_escaneo; evita unir todos los intentos.
    consulta = consulta.alias(
        escaneo=Subquery(ultimo.values('estado')[:1]),
        huella=Subquery(ultimo.values('sha256')[:1]),
    ).annotate(seguro=Case(When(escaneo='CLEAN', huella=F('comprobante__sha256'), then=True), default=False))
    return consulta.order_by('-fecha_centro', '-creado_en', 'pk')


def _flujo(consulta, datos):
    # Agrupar para presentar el período completo en un máximo de diez intervalos.
    dias = (datos['hasta'] - datos['desde']).days + 1
    paso = (dias + 9) // 10
    barras = [dict(fecha=datos['desde'] + timedelta(days=i), banco=0, aplicado=0,
                   fin=min(datos['hasta'], datos['desde'] + timedelta(days=i + paso - 1)))
              for i in range(0, dias, paso)]
    diarios = consulta.order_by().values('fecha_efectiva').annotate(
        recibido=Sum('monto_recibido'), aplicado=Sum('aplicado_neto'))
    for fecha, recibido, aplicado in diarios.values_list('fecha_efectiva', 'recibido', 'aplicado'):
        barra = barras[(fecha - datos['desde']).days // paso]
        barra['banco'] += recibido
        barra['aplicado'] += aplicado
    maximo = max(b['banco'] for b in barras)
    return {'barras': barras, 'paso': paso, 'maximo': maximo,
            'escala': [maximo * n / 4 for n in range(4, -1, -1)]}


def _csv(filas):
    respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
    respuesta['Content-Disposition'] = 'attachment; filename="movimientos.csv"'
    respuesta.write('\ufeff')
    writer = csv.writer(respuesta, delimiter=';')
    writer.writerow(['Fecha', 'Obligación', 'Estado', 'Reportado', 'Confirmado', 'Aplicado', 'Disponible'])
    for r in filas.iterator(chunk_size=500):
        ingreso = getattr(r, 'conciliacion', None)
        ref = r.solicitud.referencia_externa or ''
        if ref.lstrip().startswith(('=', '+', '-', '@')):
            ref = "'" + ref
        writer.writerow([r.fecha_centro, ref, _estado(r)[0], r.monto_reportado,
                         ingreso.monto_recibido if ingreso else '',
                         r.dinero_aplicado if ingreso else '', r.dinero_sin_destino if ingreso else ''])
    return respuesta


def _buscar(consulta, texto, nombres, registro=False):
    if not texto:
        return consulta
    criterio = Q(solicitud__referencia_externa__icontains=texto)
    if nombres:
        criterio |= Q(solicitud__nombres__icontains=texto) | Q(solicitud__apellidos__icontains=texto)
    if not registro:
        criterio |= Q(referencia_declarada__icontains=texto) | Q(conciliacion__referencia_verificada__icontains=texto)
    return consulta.filter(criterio)


def _programas(datos, numero):
    # Histórico completo de cada contrato, independiente del período comercial.
    contratos = obligaciones_autorizadas()
    if datos['institucion']:
        contratos = contratos.filter(solicitud__institucion_id=datos['institucion'])
    pagina = Paginator(contratos.order_by('-autorizada_en', 'pk'), 10).get_page(numero)
    convenios = cargar_convenios({'institucion': datos['institucion']})
    hoy = timezone.localdate()
    for foto in pagina:
        foto.convenio = _convenio_aplicable(convenios, foto.solicitud.institucion_id, hoy)
        if not foto.convenio or not foto.convenio.recuperar_valor_programa:
            continue
        _saldo_actual(foto)
    return pagina


def _saldo_actual(foto):
    try:
        foto.pendiente = Decimal(libro_pagos.estado_libro(foto)['capital'])
    except ValidationError:
        foto.revisar = True
        return
    recuperacion = Recuperacion(foto.valor_financiado, Decimal(0))
    foto.recuperado = recuperacion.recuperado(foto.capital_financiado - foto.pendiente)
    foto.faltante = recuperacion.programa - foto.recuperado



def _desglosar(reportes, consulta, tablero, convenios):
    ingresos = consulta.filter(pk__in=tablero['recuperaciones']).select_related(
        'reporte__solicitud', 'cuenta', 'aplicacion__cuota',
    ).annotate(tiene_aplicacion_registrada=tiene_aplicacion_registrada()).in_bulk()
    for ingreso in ingresos.values():
        ingreso.recuperacion = tablero['recuperaciones'][ingreso.pk]
    detallar_cuotas_aplicadas(ingresos.values(), convenios)
    for r in reportes:
        if hasattr(r, 'conciliacion'):
            r.ingreso = ingresos[r.conciliacion.pk]


def _respuesta(request, plantilla, ctx, fragmento, status=200):
    if fragmento:
        ctx['fragmento'] = fragmento
        ctx['cf'] = navegacion(request)
        if fragmento == 'panel':
            plantilla = 'financiacion_educativa/centro/panel.html'
        else:
            ctx['base_centro'] = 'financiacion_educativa/centro/fragmento.html'
    respuesta = render(request, plantilla, ctx, status=status)
    if fragmento:
        respuesta['X-Centro'] = fragmento
    return respuesta


@never_cache
@vary_on_headers('X-Centro')
@requiere_permisos_operativos(recaudos.PERMISO_CONSULTAR)
@require_GET
@instantanea_reparto()
def centro_view(request, *, ruta_tablero=False):
    _habilitado()
    hoy = timezone.localdate()
    params = request.GET.copy()
    anterior = ruta_tablero and 'vista' not in params
    vista = params.get('vista', 'reparto' if anterior else 'resumen')
    mensual = anterior or (vista in ('tesoreria', 'reparto') and params.get('bloque') == 'mensual')
    if vista not in SECCIONES:
        raise Http404
    params.setdefault('desde', hoy.replace(day=1).isoformat())
    params.setdefault('hasta', hoy.isoformat())
    if mensual:
        params.setdefault('estado', 'CONFIRMED')
    else:
        params['estado'] = 'CONFIRMED'
    form = FiltrosTableroRecaudosForm(params)
    ctx = _contexto(request, seccion_operativa='centro-financiero', form=form,
                    vista=vista, mensual=mensual, secciones=SECCIONES, titulo=SECCIONES[vista][2],
                    descripcion=SECCIONES[vista][3], local=settings.DEPLOYMENT_ENVIRONMENT == 'test')
    if leer(request)[0]:
        ctx['regresar'] = navegacion(request)['volver']
    plantilla = 'financiacion_educativa/centro/index.html'
    fragmento = request.headers.get('X-Centro', '')
    if fragmento not in ('', 'panel', 'contenido') or (fragmento and params.get('csv')):
        raise Http404
    panel = bool(params.get('detalle') or params.get('registrar'))
    if fragmento and (fragmento == 'panel') != panel:
        raise Http404
    if not form.is_valid():
        if fragmento == 'panel':
            return HttpResponse(status=400)
        return _respuesta(request, plantilla, ctx, fragmento, status=400)
    datos = form.cleaned_data
    consulta = cohorte_bancaria(datos)
    convenios = cargar_convenios(datos)
    reportes = _movimientos(datos)
    tab = params.get('tab') or {'bandejas': 'conciliar', 'reparto': 'aplicados', 'tesoreria': 'banco'}.get(vista, 'todos')
    if tab not in FILTROS:
        raise Http404
    if vista in ('tesoreria', 'reparto'):
        tab = 'banco' if vista == 'tesoreria' else 'aplicados'
    q = params.get('q', '').strip()[:100]
    caps = ctx['capacidades_operativas']
    detalle = None
    if params.get('detalle'):
        try:
            pk = UUID(params['detalle'])
        except ValueError:
            raise Http404
        detalle = get_object_or_404(reportes, pk=pk)
    ctx.update(detalle=detalle, q=q, tab=tab, datos=datos,
               aplicar=request.user.has_perm(aplicacion_cuotas.PERMISO_APLICAR) and gobernanza_libro.operacion_ordinaria())
    if detalle:
        detalle.etiqueta, detalle.color = _estado(detalle)
    elif fragmento == 'panel' and not caps['registrar_pagos']:
        return HttpResponse(status=403)
    if not detalle and params.get('registrar') and caps['registrar_pagos']:
        registros = obligaciones_autorizadas()
        if datos['institucion']:
            registros = registros.filter(solicitud__institucion_id=datos['institucion'])
        texto = params.get('buscar', '').strip()[:100]
        registros = _buscar(registros, texto, caps['solicitudes'], registro=True)
        ctx.update(registrar=True, buscar=texto, contratos=Paginator(
            registros.order_by('-autorizada_en', 'pk'), 10).get_page(params.get('p')))
    if fragmento == 'panel' or (mensual and not params.get('csv')):
        # Acumular solo el contrato de este ingreso, incluyendo el capital anterior al período.
        if hasattr(detalle, 'conciliacion'):
            pk = detalle.conciliacion.pk
            historial = historial_aplicado(consulta.filter(pk=pk), datos)
            fila = next(f for f in historial if f['pk'] == pk)
            _desglosar([detalle], consulta, {'recuperaciones': {pk: fila['recuperacion']}}, convenios)
    else:
        filas = _buscar(reportes.filter(FILTROS[tab][1]), q, caps['solicitudes'])
        if params.get('csv'):
            return _csv(filas)
        pagina = Paginator(filas, 5 if vista == 'resumen' else 15).get_page(params.get('page'))
        for r in pagina:
            r.etiqueta, r.color = _estado(r)
        desglosar = list(pagina) if vista == 'reparto' else []
        if detalle:
            desglosar.append(detalle)
        visibles = {r.conciliacion.pk for r in desglosar if hasattr(r, 'conciliacion')}
        tablero = construir_tablero(consulta, datos, convenios, visibles=visibles)
        if visibles:
            _desglosar(desglosar, consulta, tablero, convenios)
    if hasattr(detalle, 'ingreso'):
        detalle.historia = detalle.ingreso.movimientos_libro.order_by('secuencia')
        if caps['seguimiento_cartera']:
            foto = obligaciones_autorizadas().filter(pk=detalle.fotografia_id).first()
            if foto:
                _saldo_actual(foto)
                ctx['actual'] = foto
    if fragmento == 'panel':
        return _respuesta(request, plantilla, dict(ctx, r=detalle), fragmento)
    if mensual and not params.get('csv'):
        ctx.update(respaldo_mensual(consulta, convenios, form, params.get('page')))
        ctx['datos'] = datos
        ctx['atencion'] = reportes.filter(PENDIENTES).count() + ctx['totales']['cantidad_pendientes']
        return _respuesta(request, plantilla, ctx, fragmento)
    if vista == 'reparto' and caps['seguimiento_cartera']:
        ctx['programas'] = _programas(datos, params.get('programas'))
    pendientes = reportes.filter(PENDIENTES).aggregate(
        cuantos=Count('pk'), monto=Sum('monto_reportado', default=Decimal(0)),
        seguros=Count('pk', filter=Q(seguro=True)),
        importe_seguro=Sum('monto_reportado', filter=Q(seguro=True), default=Decimal(0)))
    tot = tablero['totales']
    tareas = [
        ('conciliar', 'bank', 'Por conciliar', pendientes['seguros'], pendientes['importe_seguro'], 'blue'),
        ('aplicar', 'wallet', 'Por aplicar', tot['cantidad_pendientes'], tot['pendientes'], ''),
        ('revision', 'clock', 'En revisión', pendientes['cuantos'] - pendientes['seguros'],
         pendientes['monto'] - pendientes['importe_seguro'], 'gray'),
    ]
    if vista in ('resumen', 'tesoreria'):
        ctx.update(_flujo(consulta, datos))
    ctx.update(tablero, pagina=pagina, pendientes=pendientes, tareas=tareas,
               atencion=pendientes['cuantos'] + tot['cantidad_pendientes'],
               tabs=FILTROS, tabs_actual=FILTROS[tab][0],
               cuadre=tot['confirmados'] == tot['aplicados'] + tot['pendientes'])
    return _respuesta(request, plantilla, ctx, fragmento)
