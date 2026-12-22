import unittest
from unittest.mock import patch

import httpx

from agent.clients.medical_api import MedicalAPI


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.api = MedicalAPI("http://localhost/api/v1", "test")
        self.addCleanup(self.api.close)

    @patch("agent.clients.medical_api.sleep")
    def test_retries(self, sleep):
        ok = httpx.Response(200, json={"id": 12})
        with patch.object(self.api._http, "request", side_effect=[
            httpx.ReadTimeout("timeout"), httpx.Response(503), ok,
        ]) as request:
            self.assertEqual(self.api.read("policies")["status"], "success")
            self.assertEqual(request.call_count, 3)
        with patch.object(self.api._http, "request", side_effect=[httpx.Response(502), ok]) as request:
            self.assertEqual(self.api.write("appointments", {"confirm": True}, "same")["status"], "success")
            self.assertEqual(request.call_count, 2)
            for call in request.call_args_list:
                self.assertEqual(call.kwargs["headers"]["Idempotency-Key"], "same")
        with patch.object(self.api._http, "request", return_value=httpx.Response(500)) as request:
            self.assertEqual(self.api.write("claims", {"confirm": True})["status"], "unknown")
            request.assert_called_once()

    def test_errors(self):
        for code in [401, 403, 404, 409]:
            with patch.object(self.api._http, "request",
                              return_value=httpx.Response(code, text="private-body")) as request:
                outcome = self.api.read("appointments")
                self.assertEqual(outcome["http_status"], code)
                self.assertNotIn("private-body", str(outcome))
                request.assert_called_once()
