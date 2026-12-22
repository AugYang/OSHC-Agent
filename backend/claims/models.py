from django.db import models
from django.db.models import F, Q

from common.models import DemoRecord


class Claim(DemoRecord):
    treatment_date = models.DateField(null=True)
    referral = models.BooleanField(default=False)
    invoice_reference = models.CharField(max_length=64, null=True)
    claim_number = models.CharField(max_length=40, unique=True)
    policy = models.ForeignKey("insurance.Policy", on_delete=models.PROTECT)
    treatment_type = models.CharField(max_length=80)
    claim_amount = models.DecimalField(max_digits=10, decimal_places=2)
    approved_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=16, choices=[(s, s) for s in ("submitted", "approved", "rejected")])
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["policy", "status", "submitted_at"])]
        constraints = [
            models.UniqueConstraint(fields=["policy", "invoice_reference"], name="policy_invoice"),
            models.CheckConstraint(
                condition=Q(claim_amount__gte=0, approved_amount__gte=0,
                            approved_amount__lte=F("claim_amount")), name="claim_bounds"),
        ]


class ClaimEvent(models.Model):
    claim = models.ForeignKey(Claim, related_name="history", on_delete=models.PROTECT)
    status = models.CharField(max_length=16)
    occurred_at = models.DateTimeField()
    actor = models.ForeignKey("auth.User", null=True, on_delete=models.PROTECT)

    class Meta:
        ordering = ["occurred_at", "pk"]
        constraints = [models.UniqueConstraint(fields=["claim", "status"], name="claim_event_once")]
