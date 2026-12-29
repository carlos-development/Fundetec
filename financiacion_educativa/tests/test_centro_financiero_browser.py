import os
import subprocess
from pathlib import Path
from unittest import skipUnless

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse

from .test_consolidacion_recaudos import Escenario, QA


@skipUnless(os.environ.get('EDU_PLAYWRIGHT_MODULE'), 'Requiere Playwright local')
@override_settings(**QA)
class PanelTests(Escenario, StaticLiveServerTestCase):
    def test_documento_historial_y_foco(self):
        self.registrar()
        self.client.force_login(self.actor)
        url = reverse('financiacion_educativa_web:operaciones:centro-financiero')
        resultado = subprocess.run(
            ['node', '--test', str(Path(__file__).parent / 'js/test_centro_financiero_browser.js')],
            env={**os.environ, 'CENTRO_URL': self.live_server_url + url,
                 'CENTRO_SESSION': self.client.cookies['sessionid'].value},
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
        self.assertEqual(resultado.returncode, 0, resultado.stdout + resultado.stderr)
