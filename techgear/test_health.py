from unittest.mock import patch

from django.db import OperationalError
from django.test import TestCase, override_settings


@override_settings(
    ALLOWED_HOSTS=["healthcheck.railway.app"],
    SECURE_SSL_REDIRECT=True,
    SECURE_REDIRECT_EXEMPT=[r"^healthz/$"],
)
class HealthCheckTests(TestCase):
    def test_railway_http_probe(self):
        response = self.client.get("/healthz/", HTTP_HOST="healthcheck.railway.app")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertIn("no-store", response["Cache-Control"])

    @patch("techgear.health.connection.cursor", side_effect=OperationalError("private"))
    def test_database_unavailable(self, cursor):
        response = self.client.get("/healthz/", HTTP_HOST="healthcheck.railway.app")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})
