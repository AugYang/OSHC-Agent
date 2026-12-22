from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import httpx
from django.core.management import call_command
from django.test import LiveServerTestCase
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from insurance.models import Policy
from .models import Claim


class InsuranceHTTP(LiveServerTestCase):
    def test_insurance(self):
        call_command("seed_demo_data")
        url = self.live_server_url + "/api/v1/"
        patient = User.objects.get(username="demo_patient_001")
        other = User.objects.get(username="demo_patient_002")
        admin = User.objects.create(username="test_admin", role="admin", is_staff=True)

        def auth(user):
            return {"Authorization": f"Bearer {AccessToken.for_user(user)}"}

        with httpx.Client(base_url=url, headers=auth(patient), timeout=15) as api:
            policy = api.get("policies/").raise_for_status().json()[0]
            path = f"policies/{policy['id']}/"
            self.assertTrue(api.get(path).json()["active"])
            self.assertEqual(api.get(path, headers=auth(other)).status_code, 404)
            start = Policy.objects.get(pk=policy["id"]).start_date
            for day, expected in [(29, False), (30, True), (366, False)]:
                result = api.get(path + "eligibility/", params={
                    "treatment_type": "specialist", "referral": "true",
                    "date": (start + timedelta(days=day)).isoformat(),
                }).raise_for_status().json()
                self.assertEqual(result["eligible"], expected)
            self.assertEqual(api.get(path + "coverage/", headers=auth(other)).status_code, 404)
            policy_obj = Policy.objects.get(pk=policy["id"])
            policy_obj.insurance_plan.benefits.filter(treatment_type="GP").update(period_limit=155)
            data = dict(policy_id=policy["id"], treatment_type="GP", claim_amount="100.00",
                        paid_in_full=True, confirm=True, treatment_date=str(timezone.localdate()),
                        invoice_reference="DEMO-A")
            self.assertEqual(api.post("claims/", json=data, headers=auth(other)).status_code, 404)
            self.assertEqual(api.post("claims/", json=dict(data, user_id=other.pk)).status_code, 400)
            first = api.post("claims/", json=data).raise_for_status().json()
            self.assertEqual(api.post("claims/", json=data).status_code, 409)
            second = api.post("claims/", json=dict(data, invoice_reference="DEMO-B")).raise_for_status().json()
            self.assertNotEqual(first["claim_number"], second["claim_number"])
            self.assertEqual(len(api.get("claims/", params={"claim_number": first["claim_number"]}).json()), 1)
            claim_path = f"claims/{first['id']}/"
            self.assertEqual(api.get(claim_path, headers=auth(other)).status_code, 404)
            self.assertEqual(api.get(claim_path + "status/", headers=auth(other)).status_code, 404)
            self.assertEqual(api.get(claim_path).json()["status"], "submitted")
            review = dict(confirm=True, decision="approved", approved_amount="90.00")
            self.assertEqual(api.post(claim_path + "review/", json=review).status_code, 403)
            barrier = Barrier(2)
            reviewer = auth(admin)

            def approve(record):
                barrier.wait(timeout=10)
                return api.post(f"claims/{record['id']}/review/", headers=reviewer, json=review).status_code

            with ThreadPoolExecutor(2) as pool:
                self.assertEqual(sorted(pool.map(approve, [first, second])), [200, 400])
            winner = Claim.objects.get(policy=policy_obj, approved_amount=90)
            status = api.get(f"claims/{winner.pk}/status/").json()
            self.assertEqual([h["status"] for h in status["history"]], ["submitted", "approved"])
            self.assertEqual(api.post(f"claims/{winner.pk}/review/", json=review,
                                      headers=reviewer).status_code, 409)
            remaining = api.get(path + "coverage/").json()[0]["remaining"]
            self.assertEqual(remaining, "0.00")
            pending = Claim.objects.get(policy=policy_obj, status="submitted")
            self.assertEqual(api.post(f"claims/{pending.pk}/review/", headers=reviewer,
                                      json=dict(confirm=True, decision="rejected")).status_code, 200)
