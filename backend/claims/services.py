from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException, ValidationError

from insurance.models import Policy
from insurance.services import eligibility
from .models import Claim, ClaimEvent


class Conflict(APIException):
    status_code = 409
    default_detail = "Claim already processed or invoice already submitted."


def ceiling(policy, date, treatment_type, referral, amount):
    info = eligibility(policy, date, treatment_type, referral)
    if not info["eligible"]:
        raise ValidationError({"eligibility": info["reason"]})
    estimated = (amount * info["percent"] / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return min(estimated, info["visit_limit"], info["remaining"])


@transaction.atomic
def submit(actor, policy_id, **data):
    policy = get_object_or_404(Policy.objects.select_for_update(), pk=policy_id, user_id=actor.pk)
    if Claim.objects.filter(policy=policy, invoice_reference=data["invoice_reference"]).exists():
        raise Conflict()
    ceiling(policy, data["treatment_date"], data["treatment_type"], data["referral"], data["claim_amount"])
    number = "DEMO-" + uuid4().hex.upper()
    claim = Claim.objects.create(policy=policy, claim_number=number, demo_key=number,
                                 status="submitted", **data)
    ClaimEvent.objects.create(claim=claim, actor=actor, status=claim.status, occurred_at=claim.submitted_at)
    return claim


@transaction.atomic
def review(actor, pk, decision, approved_amount=None):
    claim = get_object_or_404(Claim.objects.select_for_update(), pk=pk)
    if claim.status != "submitted":
        raise Conflict()
    policy = Policy.objects.select_for_update().get(pk=claim.policy_id)
    if decision == "approved":
        if not claim.treatment_date:
            raise ValidationError("Missing treatment date.")
        limit = ceiling(policy, claim.treatment_date, claim.treatment_type, claim.referral, claim.claim_amount)
        if not approved_amount or approved_amount > limit:
            raise ValidationError({"approved_amount": f"Expected a positive amount up to {limit} AUD."})
    elif approved_amount:
        raise ValidationError("Rejected claims cannot have a payout.")
    claim.approved_amount = approved_amount or Decimal(0)
    claim.status = decision
    claim.save(update_fields=["approved_amount", "status", "updated_at"])
    ClaimEvent.objects.create(claim=claim, actor=actor, status=decision, occurred_at=claim.updated_at)
    return claim
