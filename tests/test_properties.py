import itertools
import math
import unittest
from unittest.mock import patch

from contextlib import closing

from agent.claims import ClaimStore
from agent.gp_appointments import find_clinics
from agent.postcode_gp_directory import lookup_postcode
from rag.local_embeddings import LocalPolicyEmbeddings


class AgentProperties(unittest.TestCase):
    def test_claim_result_depends_on_both_keys(self):
        store = ClaimStore()
        with closing(store.connection):
            records = {(m, c): (s, n) for m, c, s, n in store.connection.execute(
                "SELECT member_id, claim_number, status, next_step FROM claims"
            )}
            members, claims = zip(*records)
            for member, claim in itertools.product((*members, "unknown"), (*claims, "unknown")):
                result = store.lookup(member, f" {claim.lower()} ")
                if (member, claim) in records:
                    status, step = records[member, claim]
                    self.assertEqual(result, f"模拟理赔状态：{status}。下一步：{step}")
                else:
                    self.assertIn("未查到", result)

    def test_directory_handles_missing_or_invalid_locality_fields(self):
        base = {"latitude": 0, "longitude": 0, "place name": "Example", "state abbreviation": "NSW"}
        for field, value in itertools.product(("place name", "state abbreviation"), (None, 17, [], "")):
            place = {**base, field: value}
            for candidate in (place, {k: v for k, v in place.items() if k != field}):
                with self.subTest(candidate=candidate), patch(
                    "agent.postcode_gp_directory.read_json",
                    side_effect=[{"places": [candidate]}, {"elements": []}],
                ):
                    self.assertEqual(lookup_postcode("3000")["status"], "directory_unavailable")

    def test_mutating_returned_doctors_cannot_change_future_results(self):
        for location in ("2017", "2050"):
            for clinic in find_clinics(location)["clinics"]:
                for doctor in clinic.get("doctors", []):
                    name = doctor["name"]
                    doctor["name"] = "changed by caller"
                    names = [d["name"] for c in find_clinics(location)["clinics"] for d in c.get("doctors", [])]
                    self.assertIn(name, names)
                    self.assertNotIn("changed by caller", names)

    def test_embedding_norm_case_and_batch_equivalence(self):
        encoder = LocalPolicyEmbeddings()
        texts = ["".join(chars) for chars in itertools.product("a医!", repeat=3)]
        for text, vector in zip(texts, encoder.embed_documents(texts), strict=True):
            self.assertEqual(len(vector), 4096)
            self.assertEqual(vector, encoder.embed_query(text.upper()))
            self.assertAlmostEqual(math.hypot(*vector), float(text != "!!!"))
