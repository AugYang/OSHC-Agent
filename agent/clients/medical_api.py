"""Session-scoped Django transport. Only public business data leaves this boundary."""
import json
import os
from time import sleep
from uuid import uuid4

import httpx
from dotenv import dotenv_values

from agent.booking_context import BookingContext
from agent.telemetry import request_id
from utils.path_tool import get_abs_path


def result(status, **fields):
    return {"simulated": True, "status": status, **fields}


ERRORS = {
    400: "invalid_parameters", 401: "login_required", 403: "forbidden",
    404: "not_found", 409: "conflict", 429: "rate_limited",
    500: "server_error", 502: "server_error", 503: "unavailable", 504: "timeout",
}


class MedicalAPI:
    def __init__(self, base_url, token, timeout=10):
        from agent.clients.confirmation import Confirmation

        self.base_url = base_url.rstrip("/")
        self.session = uuid4().hex
        self.booking = BookingContext()
        self.location_name = None
        self._refresh_token = None
        self.confirmation = Confirmation(self.session, self.booking)

        self._http = httpx.Client(base_url=self.base_url + "/", timeout=timeout,
                                  headers={"Authorization": f"Bearer {token}"}, trust_env=False)

    @property
    def location(self):
        return self.booking.user_location

    @location.setter
    def location(self, value):
        self.confirmation.discard()
        self.location_name = None
        self.booking.update(user_location=value, excluded_doctor=None, selected_doctor=None, selected_clinic=None)

    @classmethod
    def login(cls, base_url, username, password):
        config = {**dotenv_values(get_abs_path(".env")), **os.environ}
        url = base_url or config.get("OSHC_API_URL", "http://127.0.0.1:8000/api/v1")
        timeout = float(config.get("OSHC_HTTP_TIMEOUT", "10"))
        response = httpx.post(url.rstrip("/") + "/auth/token/",
                              json={"username": username, "password": password},
                              timeout=timeout, trust_env=False)
        response.raise_for_status()
        client = cls(url, response.json()["access"], timeout)
        client._refresh_token = response.json().get("refresh")
        account = client.read("me")
        if account["status"] != "success":
            client.close()
            raise httpx.HTTPError("Account verification failed")
        client.account = account["data"]
        client.booking.user_identity = account["data"]["id"]
        return client

    def close(self):
        self.confirmation.discard()
        self._refresh_token = None
        self._http.close()

    def read(self, path, params=None):
        return self._request("GET", path, params=params)

    def lookup(self, member_id, claim_number):
        if not claim_number.strip():
            return "请提供模拟理赔编号。"
        return json.dumps(self.read("claims", {"claim_number": claim_number.strip()}), ensure_ascii=False)

    def write(self, path, body, key=None):
        return self._request("POST", path, body=body, key=key)

    def _request(self, method, path, params=None, body=None, key=None):
        attempts = 3 if method == "GET" else 2 if key and path.startswith("appointments") else 1
        headers = {"X-Request-ID": request_id.get() or uuid4().hex}
        if key:
            headers["Idempotency-Key"] = key
        refreshed = False
        for index in range(attempts):
            if index:
                sleep(0.2 * index)
            try:
                response = self._http.request(method, path + "/", params=params, json=body, headers=headers)
            except httpx.TransportError:
                if index + 1 < attempts:
                    continue
                return result("unknown" if body else "failure", error="network_error")
            if response.status_code == 401 and self._refresh_token and not refreshed:
                refreshed = True
                try:
                    renewal = self._http.post("auth/token/refresh/", json={"refresh": self._refresh_token})
                    renewal.raise_for_status()
                    tokens = renewal.json()
                    self._http.headers["Authorization"] = "Bearer " + tokens["access"]
                    self._refresh_token = tokens.get("refresh", self._refresh_token)
                except (httpx.HTTPError, ValueError, KeyError):
                    return result("failure", http_status=401, error="login_required")
                # Replay only after an explicit authentication rejection, never on ambiguous writes.
                try:
                    response = self._http.request(method, path + "/", params=params, json=body, headers=headers)
                except httpx.TransportError:
                    return result("unknown" if body else "failure", error="network_error")
            code = response.status_code
            if code in (500, 502, 503, 504) and index + 1 < attempts:
                continue
            if not response.is_success:
                status = "conflict" if code == 409 else "failure"
                if body and code >= 500:
                    status = "unknown"
                return result(status, http_status=code, error=ERRORS.get(code, "request_failed"))
            try:
                data = response.json()
            except ValueError:
                return result("unknown" if body else "failure", error="invalid_response")
            if isinstance(data, dict) and "results" in data:
                return result("success" if data["results"] else "insufficient_data",
                              data=data["results"], count=data["count"], has_more=bool(data["next"]))
            return result("success" if data else "insufficient_data", data=data)
