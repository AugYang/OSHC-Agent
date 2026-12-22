import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rag.local_embeddings import LocalPolicyEmbeddings
from rag.rag_service import RagSummarizeService
from rag.vector_store import VectorStoreService
from utils.config_handler import chroma_conf


QUESTIONS = [
    ("essential", "GP 理赔材料", 2),
    ("plus", "普通 GP 门诊保障与金额", 4),
    ("essential", "专科门诊与转诊", 5),
    ("plus", "常规洗牙和非处方药", 6),
    ("essential", "What paperwork do I need for a GP claim?", 2),
    ("plus", "Is a referral required for a specialist?", 5),
    ("plus", "What is the GP reimbursement cap?", 4),
    ("essential", "Is dental cleaning covered?", 6),
    ("plus", "How do I submit a claim?", 3),
    ("essential", "Do I need a receipt?", 2),
]


class HybridTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.rag = RagSummarizeService(VectorStoreService(LocalPolicyEmbeddings(), temp.name))

    def test_first_hit(self):
        for plan, question, section in QUESTIONS:
            with self.subTest(question=question):
                docs = self.rag.retrieve(question, plan)
                self.assertEqual((docs[0].metadata["source"], docs[0].metadata["section_id"]),
                                 (plan + ".md", str(section)))
                self.assertTrue(all(d.metadata["plan"] in (plan, "shared") for d in docs))

    def test_guides(self):
        for query, filename in [("direct billing", "billing.md"), ("改期", "appointment.md"),
                                ("登录过期", "faq.md"), ("理赔材料", "guide.md")]:
            docs = self.rag.retrieve(query, "shared", k=1)
            self.assertEqual([d.metadata["source"] for d in docs], [filename])
        self.assertEqual(self.rag.retrieve("飞船维修", "plus"), [])
        self.assertEqual(self.rag.retrieve("GP 理赔材料", "standard")[0].metadata["plan"], "essential")

    def test_update_and_repeat(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(chroma_conf, data_path=tmp):
            doc = Path(tmp, "plus.md")
            doc.write_text("# DEMO\n## 第 1 节 等待期\n旧规定\n## 第 1 节 等待期\n旧规定")
            store = VectorStoreService(LocalPolicyEmbeddings(), str(Path(tmp, "db")))
            store.load_document()
            store.load_document()
            self.assertEqual(len(store.vector_store.get()["ids"]), 1)
            doc.write_text("# DEMO\n## 第 1 节 等待期\n新规定")
            store.load_document()
            self.assertEqual(store.vector_store.get()["documents"], ["第 1 节 等待期\n新规定"])
