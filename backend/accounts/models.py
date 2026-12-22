from django.contrib.auth.models import User as AuthUser
from django.db import models

from common.models import DemoRecord


class User(AuthUser, DemoRecord):
    class Role(models.TextChoices):
        PATIENT = "patient"
        DOCTOR = "doctor"
        ADMIN = "admin"

    role = models.CharField(max_length=10, choices=Role, default=Role.PATIENT)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(role__in=["patient", "doctor", "admin"]),
                                   name="valid_role")
        ]
