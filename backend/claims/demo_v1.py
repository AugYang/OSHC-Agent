"""Frozen DEMO bootstrap shared by migration 0002 and new demo installations."""
from django.utils import timezone


def install_demo_rules(apps, schema_editor=None):
    Plan = apps.get_model("insurance", "InsurancePlan")
    Benefit = apps.get_model("insurance", "Benefit")
    Claim = apps.get_model("claims", "Claim")
    Event = apps.get_model("claims", "ClaimEvent")
    for key, kind, days, limit, cap, percent in [
        ("essential", "GP", 0, 600, 60, 80),
        ("plus", "GP", 0, 900, 90, 90),
        ("plus", "specialist", 30, 500, 100, 80),
    ]:
        plan = Plan.objects.filter(rule_key=key, demo_key="DEMO-" + key).first()
        if plan:
            Benefit.objects.get_or_create(
                plan=plan, treatment_type=kind,
                defaults=dict(waiting_days=days, period_limit=limit, visit_limit=cap,
                              percent=percent, referral_required=kind == "specialist"),
            )
    for claim in Claim.objects.all().iterator():
        if claim.demo_key and claim.demo_key.startswith("DEMO-claim-") and not claim.treatment_date:
            Claim.objects.filter(pk=claim.pk).update(treatment_date=timezone.localdate(claim.submitted_at))
        Event.objects.get_or_create(claim=claim, status="submitted",
                                    defaults={"occurred_at": claim.submitted_at})
        if claim.status != "submitted":
            Event.objects.get_or_create(claim=claim, status=claim.status,
                                        defaults={"occurred_at": claim.updated_at})
