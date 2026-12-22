from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum

from claims.models import Claim


def active(policy, date):
    return policy.status == "active" and policy.start_date <= date <= policy.end_date


def eligibility(policy, date, treatment_type, referral=False):
    rule = policy.insurance_plan.benefits.filter(treatment_type=treatment_type).first()
    result = dict(simulated=True, date=date, treatment_type=treatment_type,
                  active=active(policy, date), covered=bool(rule), eligible=False)
    if not rule:
        result["reason"] = "excluded" if treatment_type in {
            "specialist", "dental_cleaning", "otc"
        } else "manual_review"
        return result
    used = Claim.objects.filter(policy=policy, treatment_type=treatment_type,
                                status="approved").aggregate(total=Sum("approved_amount"))["total"]
    remaining = max(Decimal("0.00"), rule.period_limit - (used or 0))
    start = policy.start_date + timedelta(days=rule.waiting_days)
    result.update(waiting_until=start, waiting_complete=date >= start,
                  referral_required=rule.referral_required, remaining=remaining,
                  period_limit=rule.period_limit, visit_limit=rule.visit_limit, percent=rule.percent)
    for failed, reason in [
        (not result["active"], "inactive"),
        (date < start, "waiting_period"),
        (rule.referral_required and not referral, "referral_required"),
        (not remaining, "exhausted"),
    ]:
        if failed:
            result["reason"] = reason
            return result
    result["eligible"] = True
    return result
