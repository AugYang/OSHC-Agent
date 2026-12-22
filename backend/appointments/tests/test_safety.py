import json
from uuid import uuid4
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.db import connection
from rest_framework.test import APIClient

from accounts.models import User
from appointments.models import Appointment, Receipt
from schedules.models import Schedule


@pytest.mark.django_db
def test_rollback_and_idempotency(monkeypatch):
    assert connection.vendor == "mysql"
    call_command("seed_demo_data")
    client = APIClient()
    patient = User.objects.get(username="demo_patient_002")
    client.force_authenticate(patient)
    slot = Schedule.objects.filter(is_available=True, start_time__hour=15).first()
    headers = {"HTTP_IDEMPOTENCY_KEY": uuid4().hex}
    body = {"confirm": True, "schedule_id": slot.pk}
    path = "/api/v1/appointments/"

    def fail_after_reservation(*args, **kwargs):
        assert not Schedule.objects.get(pk=slot.pk).is_available
        raise RuntimeError("simulated insert failure")

    with monkeypatch.context() as mock:
        mock.setattr(Appointment.objects, "create", fail_after_reservation)
        failed = client.post(path, body, format="json", **headers)
        assert failed.status_code == 500
        assert b"insert failure" not in failed.content
    slot.refresh_from_db()
    assert slot.is_available
    assert not Receipt.objects.filter(actor_id=patient.pk).exists()
    assert not Appointment.objects.filter(schedule=slot).exists()
    first = client.post(path, body, format="json", **headers)
    second = client.post(path, body, format="json", **headers)
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert Appointment.objects.filter(schedule=slot, occupied=True).count() == 1
    assert Receipt.objects.filter(actor_id=patient.pk).count() == 1
    slot.refresh_from_db()
    assert not slot.is_available
    with patch("common.observability.logger.info") as log:
        duplicate = client.post(path, {**body, "symptoms": "private-symptoms"},
                                format="json", HTTP_IDEMPOTENCY_KEY=uuid4().hex)
    assert duplicate.status_code == 409
    entry = json.loads(log.call_args.args[0])
    assert entry["category"] == "appointment_conflict"
    assert "private-symptoms" not in str(entry)
    assert client.get(path + "99999999/").status_code == 404


@pytest.mark.django_db
def test_login_failure_and_safe_metadata():
    client = APIClient()
    rid = uuid4().hex
    with patch("common.observability.logger.info") as log:
        response = client.post("/api/v1/auth/token/?postcode=sensitive", {
            "username": "secret-user", "password": "secret-value",
        }, format="json", HTTP_X_REQUEST_ID=rid)
    assert response.status_code == 401
    assert response["X-Request-ID"] == rid
    entry = json.loads(log.call_args.args[0])
    assert entry["category"] == "authentication"
    assert entry["request_id"] == rid and entry["duration_ms"] >= 0
    assert not any(value in str(entry) for value in ("secret", "sensitive"))
