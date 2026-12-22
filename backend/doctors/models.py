from django.db import models

from common.models import DemoRecord


class DoctorProfile(DemoRecord):
    user = models.OneToOneField("accounts.User", on_delete=models.PROTECT,
                                limit_choices_to={"role": "doctor"})
    clinic = models.ForeignKey("clinics.Clinic", on_delete=models.PROTECT)
    specialization = models.CharField(max_length=80, default="GP")
    qualification = models.CharField(max_length=120)
    experience_years = models.PositiveSmallIntegerField()
    consultation_fee = models.DecimalField(max_digits=8, decimal_places=2)
    languages = models.JSONField(default=list)
    is_available = models.BooleanField(default=True)

    class Meta:
        indexes = [models.Index(fields=["clinic", "specialization", "is_available"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(consultation_fee__gte=0), name="positive_fee")
        ]
