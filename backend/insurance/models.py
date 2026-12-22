from django.db import models

from common.models import DemoRecord


class InsurancePlan(DemoRecord):
    name = models.CharField(max_length=100)
    coverage_type = models.CharField(max_length=60)
    rule_key = models.SlugField(unique=True)


class Policy(DemoRecord):
    policy_number = models.CharField(max_length=40, unique=True)
    user = models.ForeignKey("accounts.User", on_delete=models.PROTECT,
                             limit_choices_to={"role": "patient"})
    insurance_plan = models.ForeignKey(InsurancePlan, on_delete=models.PROTECT)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=16, choices=[(s, s) for s in ("active", "expired", "cancelled")])

    class Meta:
        indexes = [models.Index(fields=["user", "status", "end_date"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(end_date__gte=models.F("start_date")),
                                   name="policy_dates")
        ]


class Benefit(models.Model):
    plan = models.ForeignKey(InsurancePlan, related_name="benefits", on_delete=models.PROTECT)
    treatment_type = models.CharField(max_length=40)
    waiting_days = models.PositiveSmallIntegerField()
    period_limit = models.DecimalField(max_digits=10, decimal_places=2)
    visit_limit = models.DecimalField(max_digits=10, decimal_places=2)
    percent = models.PositiveSmallIntegerField()
    referral_required = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["plan", "treatment_type"], name="plan_benefit"),
            models.CheckConstraint(
                condition=models.Q(percent__lte=100, visit_limit__gte=0, period_limit__gte=0),
                name="valid_benefit"),
        ]
