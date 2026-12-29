from django.urls import path

from . import centro, views
from .tablero_recaudos import tablero_view
from . import seguimiento
from . import libro
from . import politicas_libro
from financiacion_educativa.web import recaudos


app_name = 'operaciones'

urlpatterns = [
    path('recaudos/centro/', centro.centro_view, name='centro-financiero'),
    path('politicas-libro/', politicas_libro.listado_view, name='politicas-libro'),
    path('politicas-libro/control/', politicas_libro.control_view, name='control-piloto-libro'),
    path('politicas-libro/alcances/', politicas_libro.alcances_view, name='alcances-libro'),
    path('politicas-libro/<int:propuesta_id>/', politicas_libro.detalle_view, name='politica-detalle'),
    path('recaudos/libro/<uuid:movimiento_id>/compensar/', libro.compensar_view, name='libro-compensar'),
    path('recaudos/ingresos/<uuid:ingreso_id>/libro/', libro.consulta_view, name='libro-ingreso'),
    path('recaudos/ingresos/<uuid:ingreso_id>/previsualizar/', libro.preview_view, name='libro-preview'),
    path('seguimiento-cartera/', seguimiento.seguimiento_view, name='seguimiento-cartera'),
    path('seguimiento-cartera/<uuid:application_id>/', seguimiento.detalle_view, name='seguimiento-detalle'),
    path('recaudos/tablero/', tablero_view, name='tablero-recaudos'),
    path('recaudos/', recaudos.bandeja_view, name='recaudos'),
    path('recaudos/evidencias/<uuid:archivo_id>/', recaudos.evidencia_propia_view, name='evidencia-propia'),
    path('recaudos/<uuid:reporte_id>/', recaudos.detalle_operativo_view, name='recaudo-detalle'),
    path('recaudos/<uuid:reporte_id>/aplicar-cuota/', recaudos.aplicar_cuota_view, name='recaudo-aplicar-cuota'),
    path('recaudos/<uuid:reporte_id>/confirmar/', recaudos.confirmar_view, name='recaudo-confirmar'),
    path('recaudos/<uuid:reporte_id>/rechazar/', recaudos.rechazar_view, name='recaudo-rechazar'),
    path('recaudos/<uuid:reporte_id>/evidencia/', recaudos.evidencia_view, name='recaudo-evidencia'),
    path('recaudos/<uuid:reporte_id>/soporte/', recaudos.soporte_operativo_view, name='recaudo-soporte'),
    path('', views.inicio_view, name='inicio'),
    path('solicitudes/', views.solicitudes_view, name='solicitudes'),
    path('bandejas/', views.bandejas_view, name='bandejas'),
    path('instituciones/', views.instituciones_view, name='instituciones'),
    path('obligaciones/', views.obligaciones_view, name='obligaciones'),
    path('obligaciones/<uuid:application_id>/', views.obligacion_detalle_view, name='obligacion-detalle'),
    path('obligaciones/<uuid:application_id>/registrar-pago-recibido/', recaudos.registrar_pago_recibido_view, name='registrar-pago-recibido'),
    path(
        'revision-documental/',
        views.revision_documental_view,
        name='revision-documental',
    ),
    path(
        'documentos/<uuid:application_id>/previsualizar/',
        views.previsualizar_documento_operativo_view,
        name='documento-previsualizar',
    ),
    path(
        'documentos/<uuid:application_id>/aceptar/',
        views.aceptar_documento_view,
        name='documento-aceptar',
    ),
    path(
        'documentos/<uuid:application_id>/solicitar-correccion/',
        views.solicitar_correccion_documento_view,
        name='documento-solicitar-correccion',
    ),
    path(
        'solicitudes/<uuid:application_id>/',
        views.solicitud_detalle_view,
        name='solicitud-detalle',
    ),
    path(
        'solicitudes/<uuid:application_id>/revision-documental/',
        views.revision_documento_view,
        name='revision-documento',
    ),
]
