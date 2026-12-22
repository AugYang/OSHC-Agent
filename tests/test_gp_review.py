import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent.tools.agent_tools import build_tools


class GPReviewTest(unittest.TestCase):
    def test_fee_lookup_keeps_evidence_when_doctor_review_fails(self):
        payloads = {}

        class ReviewModel:
            def invoke(self, messages):
                role = messages[0].content.split()[1]
                payloads[role] = json.loads(messages[1].content)
                if role == "location,":
                    raise RuntimeError("offline model failure")
                return SimpleNamespace(text="Confirm billing conditions with the clinic.")

        with patch.dict("os.environ", {"TAVILY_API_KEY": ""}):
            lookup = next(tool for tool in build_tools(None, None, ReviewModel())
                          if tool.name == "find_oshc_gp_appointments")
            args = {"location": "Parkville", "patient_type": "new"}
            simple = lookup.invoke(args)
            self.assertNotIn("reviews", simple)
            result = lookup.invoke({**args, "review_fees": True})
        self.assertEqual(payloads["location,"], payloads["Bupa"])
        self.assertEqual(result["clinics"], simple["clinics"])
        self.assertEqual(result["reviews"]["doctor_matches"]["status"], "unavailable")
        self.assertEqual(result["reviews"]["clinic_fees"]["status"], "reviewed")
