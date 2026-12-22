from django.db import models

from common.models import DemoRecord


class Appointment(DemoRecord):
    class Status(models.TextChoices):
        PENDING = "pending"
        ACCEPTED = "accepted"
        CANCELLED = "cancelled"
        COMPLETED = "completed"

    patient = models.ForeignKey("accounts.User", on_delete=models.PROTECT,
                                limit_choices_to={"role": "patient"})
    schedule = models.ForeignKey("schedules.Schedule", on_delete=models.PROTECT)
    status = models.CharField(max_length=16, choices=Status, default=Status.PENDING)
    symptoms = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # MySQL permits multiple NULLs in a unique key. Only cancellation releases a slot.
    occupied = models.GeneratedField(
        expression=models.Case(models.When(status="cancelled", then=models.Value(None)),
                               default=models.Value(True)),
        output_field=models.BooleanField(), db_persist=True, null=True,
    )

    class Meta:
        indexes = [models.Index(fields=["patient", "status", "created_at"])]
        constraints = [
            models.UniqueConstraint(fields=["schedule", "occupied"], name="single_occupant"),
            models.CheckConstraint(condition=models.Q(status__in=[
                "pending", "accepted", "cancelled", "completed"]),
                name="appointment_status"),
        ]


class Receipt(models.Model):
    actor = models.ForeignKey("auth.User", on_delete=models.CASCADE)
    key_hash = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    result = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["actor", "key_hash"], name="actor_command_key")
        ]
