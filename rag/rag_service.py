from langchain_core.documents import Document

from rag.hybrid import fuse, lexical_ranks, rewrite
from rag.vector_store import VectorStoreService
from utils.config_handler import chroma_conf


class RagSummarizeService:
    def __init__(self, vector_store=None):
        self.vector_store = vector_store if vector_store is not None else VectorStoreService()
        self.vector_store.load_document()

    def retrieve(self, query, plan, k=None):
        plan = {"standard": "essential"}.get(plan.lower(), plan.lower())
        if plan not in ("essential", "plus", "shared"):
            return []
        store = self.vector_store.vector_store
        where = {"plan": {"$in": sorted({plan, "shared"})}}
        corpus = store.get(where=where, include=["documents", "metadatas"])
        docs = [Document(page_content=text, metadata=meta)
                for text, meta in zip(corpus["documents"], corpus["metadatas"])]
        if not docs:
            return []
        ranks = lexical_ranks(docs, query, self.vector_store.local)
        if not ranks:
            return []
        k = chroma_conf["k"] if k is None else k
        depth = min(len(docs), max(k, chroma_conf["candidate_k"]))
        hits = store.similarity_search(rewrite(query), k=depth, filter=where)
        indices = {doc.page_content: i for i, doc in enumerate(docs)}
        ranks.append([indices[d.page_content] for d in hits if d.page_content in indices])
        # Give matching plan clauses their own list alongside shared documentation.
        plan_hits = [i for i in ranks[0] if docs[i].metadata["plan"] == plan]
        if plan != "shared" and plan_hits:
            ranks.append(plan_hits)
        order = fuse(ranks, depth, chroma_conf["rrf_constant"])
        return [docs[i] for i in order[:k]]

    def rag_summarize(self, query: str, plan: str) -> str:
        docs = self.retrieve(query, plan)
        if not docs:
            return "未找到该计划的保单证据，需要人工核实。"
        return "\n\n".join(
            f"【{doc.metadata['title']} · {doc.metadata['section']}】"
            f" ({doc.metadata['source']})\n{doc.page_content}" for doc in docs
        )
