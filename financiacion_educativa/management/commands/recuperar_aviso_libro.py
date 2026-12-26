"""Selective recovery of a missing notice, never a replay of the ledger."""
from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from financiacion_educativa.models import OutboxCorreoEducativo, SolicitudFinanciacionEducativa
from financiacion_educativa.models_libro import MovimientoLibroEducativo
from financiacion_educativa.services.notificaciones_pagos import (
    PREFIJO_LIBRO, destinatario_verificado, registrar_aviso_movimiento,
)


class Command(BaseCommand):
    help = 'Consulta un movimiento. Solo --encolar crea la intención ausente, sin despachar la cola.'

    def add_arguments(self, parser):
        parser.add_argument('--movimiento', required=True, type=UUID)
        parser.add_argument('--encolar', action='store_true')

    @transaction.atomic
    def handle(self, *args, movimiento, encolar, **options):
        try:
            m = MovimientoLibroEducativo.objects.get(pk=movimiento)
        except MovimientoLibroEducativo.DoesNotExist as exc:
            raise CommandError('Movimiento inexistente.') from exc
        solicitudes = SolicitudFinanciacionEducativa.objects
        if encolar:
            solicitudes = solicitudes.select_for_update()
        solicitud = solicitudes.get(pk=m.fotografia.solicitud_id)
        previo = OutboxCorreoEducativo.objects.filter(clave_idempotencia=f'{PREFIJO_LIBRO}{m.pk}').first()
        if previo:
            return f'Ya existe una intención en {previo.estado}. Sin cambios.'
        if solicitud.estado == 'CANCELLED' or hasattr(m, 'compensacion'):
            raise CommandError('Aviso superado. No se encola.')
        if not destinatario_verificado(solicitud):
            raise CommandError('El titular requiere verificación. No se encola.')
        if not encolar:
            return 'Aviso recuperable. Simulación sin cambios.'
        if not settings.FINANCIACION_EDUCATIVA_BREB_PAYMENT_EMAILS_ENABLED:
            raise CommandError('Avisos deshabilitados.')
        aviso, creado = registrar_aviso_movimiento(m)
        if not creado or aviso.estado != 'PENDING':
            raise CommandError('Cambió el estado. Revise el movimiento.')
        return 'Una intención pendiente. No se ejecutó el despacho.'
