import hashlib
import json

from django.contrib.auth import get_user_model
from django.db import IntegrityError, OperationalError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, ValidationError

from accounts.models import User
from clinics.models import ClinicInsurance
from insurance.models import Policy
from schedules.models import Schedule
from .models import Appointment, Receipt
from .permissions import visible_to


class Conflict(APIException):
    status_code = 409
    default_detail = "Appointment or slot conflict."


TRANSITIONS = {
    "pending": {"accept": "accepted", "cancel": "cancelled", "reschedule": "pending"},
    "accepted": {"complete": "completed", "cancel": "cancelled", "reschedule": "pending"},
}


def billing(patient_id, slot):
    plans = Policy.objects.filter(
        user_id=patient_id, status="active", start_date__lte=slot.date, end_date__gte=slot.date,
        insurance_plan__coverage_type="OSHC",
    ).values("insurance_plan_id")
    links = ClinicInsurance.objects.filter(
        clinic_id=slot.doctor.clinic_id, insurance_plan_id__in=plans, is_active=True,
    )
    if links.filter(direct_billing=True).exists():
        return {"direct_billing": True}
    return {"direct_billing": False, "warning": "未确认直接结算，可能需要先付款或承担差额。保险保障及报销以保单条款为准。"}


def reserve(patient_id, slot, replacing=None):
    now = timezone.localtime()
    doctor = slot.doctor
    if (not slot.is_available or not doctor.is_available or not doctor.clinic.is_active
            or not doctor.user.is_active or doctor.user.role != "doctor"
            or slot.room.clinic_id != doctor.clinic_id
            or (slot.date, slot.start_time) <= (now.date(), now.time())):
        raise Conflict("Slot unavailable.")
    occupied = Appointment.objects.filter(occupied=True).exclude(pk=replacing)
    if occupied.filter(schedule=slot).exists() or occupied.filter(
        patient_id=patient_id, schedule__date=slot.date, schedule__start_time=slot.start_time
    ).exists():
        raise Conflict()
    slot.is_available = False
    slot.save(update_fields=["is_available"])


def apply_command(actor, action, pk, data):
    visit = None
    patient_id = actor.pk
    if action != "create":
        visit = get_object_or_404(visible_to(Appointment.objects.all(), actor).select_for_update(), pk=pk)
        patient_id = visit.patient_id
        if "expected_updated_at" in data and visit.updated_at != data["expected_updated_at"]:
            raise Conflict("Appointment changed. Refresh before confirming.")
        target = TRANSITIONS.get(visit.status, {}).get(action)
        if not target:
            raise Conflict("Invalid status transition.")
    if action in {"create", "reschedule"}:
        get_object_or_404(User.objects.select_for_update(), pk=patient_id, role="patient", is_active=True)
    ids = {visit.schedule_id} if visit else set()
    if "schedule_id" in data:
        ids.add(data["schedule_id"])
    locked = {s.pk: s for s in Schedule.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
    if len(locked) != len(ids):
        raise NotFound("Schedule not found.")
    result = {}
    if action in {"create", "reschedule"}:
        slot = locked[data["schedule_id"]]
        reserve(patient_id, slot, pk)
        result = billing(patient_id, slot)
    if visit is None:
        visit = Appointment.objects.create(patient_id=patient_id, schedule=slot,
                                           symptoms=data.get("symptoms", ""))
    else:
        if action in {"cancel", "reschedule"}:
            old = locked[visit.schedule_id]
            old.is_available = True
            old.save(update_fields=["is_available"])
        if action == "reschedule":
            visit.schedule = slot
        visit.status = target
        visit.save(update_fields=["schedule", "status", "updated_at"])
    return dict(result, id=visit.pk, schedule_id=visit.schedule_id, status=visit.status)


def execute(actor, action, pk, data, key):
    if not key or not key.strip() or len(key) > 128:
        raise ValidationError("Idempotency-Key required (1-128 characters).")
    payload = json.dumps([action, pk, data], sort_keys=True, default=str)
    fingerprint = hashlib.sha256(payload.encode()).hexdigest()
    try:
        with transaction.atomic():
            # Serialize same-actor retries before the receipt FK takes a shared user lock.
            get_object_or_404(get_user_model().objects.select_for_update(), pk=actor.pk, is_active=True)
            receipt, created = Receipt.objects.get_or_create(
                actor=actor, key_hash=hashlib.sha256(key.encode()).hexdigest(),
                defaults={"fingerprint": fingerprint},
            )
            if not created:
                if receipt.fingerprint != fingerprint:
                    raise Conflict("Idempotency key reused with different parameters.")
                if pk is not None:
                    get_object_or_404(visible_to(Appointment.objects.all(), actor), pk=pk)
                return receipt.result
            receipt.result = apply_command(actor, action, pk, data)
            receipt.save(update_fields=["result"])
            return receipt.result
    except IntegrityError as exc:
        if exc.args[0] == 1062:
            raise Conflict() from exc
        raise
    except OperationalError as exc:
        if exc.args[0] in (1205, 1213):
            raise Conflict("Retry with the same Idempotency-Key.") from exc
        raise
