from decimal import Decimal
from datetime import date
import hashlib
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageDraw

from financiacion_educativa.choices import (
    EstadoConfiguracionFinanciera,
    MetodoCalculoFinanciero,
    PoliticaCausacionInteres,
    PoliticaRedondeoFinanciero,
)
from financiacion_educativa.models import ConfiguracionFinancieraEducativa
from financiacion_educativa.services.solicitudes import (
    DatosSolicitudFinanciacion,
    crear_solicitud_financiacion,
)
from instituciones.models import Institucion


def crear_institucion(sufijo='1'):
    institucion = Institucion.objects.create(
        nombre_comercial=f'Institucion {sufijo}',
        razon_social=f'Institucion {sufijo} SAS',
        numero_identificacion_tributaria=f'90000000{sufijo}',
    )
    # Explicit legacy profile for existing test fixtures, never a production default.
    from financiacion_educativa.models import ConfiguracionAnexoMatriculaEducativa
    ConfiguracionAnexoMatriculaEducativa.objects.create(institucion=institucion,
        perfil='FUNDETEC_FO_AD_005', activa=True)
    return institucion


def crear_solicitud(
    institucion=None,
    referencia='REF-001',
    usuario=None,
    correo=None,
    plazo_meses=12,
    valor_plan=Decimal('1000000.00'),
):
    institucion = institucion or crear_institucion()
    correo_solicitud = correo or (
        usuario.email if usuario is not None and usuario.email else ''
    )
    if not correo_solicitud and usuario is not None:
        huella_referencia = hashlib.sha256(
            referencia.encode('utf-8')
        ).hexdigest()[:16]
        correo_solicitud = f'solicitud-{huella_referencia}@example.test'
    correo_solicitud = correo_solicitud or 'ana@example.com'
    return crear_solicitud_financiacion(
        institucion=institucion,
        usuario=usuario,
        datos=DatosSolicitudFinanciacion(
            referencia_externa=referencia,
            nombres='ANA MARIA',
            apellidos='PEREZ LOPEZ',
            celular='3001234567',
            correo=correo_solicitud,
            direccion='Calle 10 # 20-30',
            valor_plan=valor_plan,
            plazo_meses=plazo_meses,
            nombre_curso='Tecnico en Sistemas',
            tipo_curso='TECNICO',
            correlation_id=f'corr-{referencia}',
        ),
    )


def crear_configuracion_financiera(
    *,
    version=1,
    vigente_desde=date(2026, 1, 1),
    vigente_hasta=None,
    estado=EstadoConfiguracionFinanciera.ACTIVE,
    tasa_interes=Decimal('1'),
):
    return ConfiguracionFinancieraEducativa.objects.create(
        codigo='EDU_STANDARD',
        version=version,
        vigente_desde=vigente_desde,
        vigente_hasta=vigente_hasta,
        estado=estado,
        porcentaje_originacion=Decimal('10'),
        porcentaje_iva_originacion=Decimal('19'),
        porcentaje_fondo_garantias=Decimal('2'),
        proveedor_fondo_garantias='Figarantias',
        porcentaje_seguro_vida=Decimal('0.3711'),
        proveedor_seguro_vida='SURA',
        tasa_interes_mensual=tasa_interes,
        moneda='COP',
        metodo_calculo=MetodoCalculoFinanciero.FRENCH_AMORTIZATION,
        politica_redondeo=PoliticaRedondeoFinanciero.COP_PESO_HALF_UP,
        politica_causacion=PoliticaCausacionInteres.DAILY_30,
    )


def imagen_jpeg_prueba(nombre='documento.jpg', marca='documento-prueba'):
    digest = hashlib.sha256(str(marca).encode('utf-8')).digest()
    imagen = Image.new('RGB', (1200, 800), (35 + digest[0] % 180, 90, 140))
    dibujo = ImageDraw.Draw(imagen)
    dibujo.rectangle(
        (80, 80, 1120, 720),
        outline=(digest[1], digest[2], digest[3]),
        width=24,
    )
    dibujo.text((120, 120), digest.hex(), fill=(255, 255, 255))
    salida = BytesIO()
    imagen.save(salida, format='JPEG', quality=90)
    return SimpleUploadedFile(
        nombre,
        salida.getvalue(),
        content_type='image/jpeg',
    )


def aceptar_terminos_fixture(solicitud):
    """Prepara evidencia sintética sin alterar el estado de la solicitud."""
    from financiacion_educativa.choices import TipoConsentimiento
    from financiacion_educativa.models import Consentimiento, VersionTerminosFinanciacion
    from financiacion_educativa.services.consentimientos import registrar_consentimiento
    from financiacion_educativa.services.terminos import publicar_version_terminos

    version, creada = VersionTerminosFinanciacion.objects.get_or_create(
        tipo=TipoConsentimiento.TERMS,
        version='fixture-terminos-contractuales-v1',
        defaults={
            'titulo': 'Texto sintetico exclusivo para pruebas',
            'contenido': 'Texto sintetico completo sin validez juridica para pruebas.',
            'obligatorio': True,
        },
    )
    if creada:
        version = publicar_version_terminos(version=version)
    if not Consentimiento.objects.filter(
        solicitud=solicitud, usuario=solicitud.usuario,
        tipo=version.tipo, version_texto=version.version,
    ).exists():
        registrar_consentimiento(
            solicitud=solicitud, usuario=solicitud.usuario,
            tipo=version.tipo, version_texto=version.version,
            texto=version.contenido,
        )
    return version
