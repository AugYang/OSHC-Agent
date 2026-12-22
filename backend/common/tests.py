from unittest.mock import patch

from django.db import OperationalError
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient


@override_settings(ALLOWED_HOSTS=["testserver"], CORS_ALLOWED_ORIGINS=["http://localhost:8501"])
class InfrastructureTests(SimpleTestCase):
    client_class = APIClient

    def test_private_endpoint(self):
        response = self.client.get("/api/v1/me/")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["status"], 401)
        self.assertIn("Bearer", response["WWW-Authenticate"])

    def test_unknown_route(self):
        response = self.client.get("/api/v1/missing/")
        self.assertEqual(response.json()["error"]["status"], 404)

    def test_cors(self):
        for origin in ["http://localhost:8501", "https://other.example"]:
            response = self.client.options(
                "/api/v1/me/", HTTP_ORIGIN=origin, HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET"
            )
            self.assertEqual(response.get("Access-Control-Allow-Origin"),
                             origin if origin.startswith("http://localhost") else None)

    @patch("common.views.connection")
    def test_health(self, connection):
        for url in ["/api/health/", "/api/v1/health/"]:
            self.assertEqual(self.client.get(url).json(), {"status": "ok"})
        connection.cursor.side_effect = OperationalError("private database details")
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"private", response.content)

    def test_docs(self):
        self.assertEqual(self.client.get("/api/v1/docs/").status_code, 200)
        schema = self.client.get("/api/v1/schema/?format=json").json()
        self.assertIn("/api/v1/auth/token/", schema["paths"])
        self.assertIn("/api/v1/me/", schema["paths"])
