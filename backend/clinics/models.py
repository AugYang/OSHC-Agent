from django.db import models

from common.models import DemoRecord


class Clinic(DemoRecord):
    name = models.CharField(max_length=150)
    address = models.CharField(max_length=200)
    suburb = models.CharField(max_length=80)
    postcode = models.CharField(max_length=4, db_index=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    phone = models.CharField(max_length=32)
    opening_hours = models.JSONField()
    is_active = models.BooleanField(default=True)


class ClinicInsurance(DemoRecord):
    clinic = models.ForeignKey(Clinic, on_delete=models.PROTECT)
    insurance_plan = models.ForeignKey("insurance.InsurancePlan", on_delete=models.PROTECT)
    direct_billing = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["clinic", "insurance_plan"], name="clinic_plan")
        ]
