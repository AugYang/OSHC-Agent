import hashlib
from pathlib import Path
from threading import RLock

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from model.factory import EmbeddingsFactory
from model.ollama_embeddings import OllamaEmbeddings
from rag.local_embeddings import LocalPolicyEmbeddings
from utils.config_handler import chroma_conf
from utils.path_tool import get_abs_path


_INDEX_LOCK = RLock()


class VectorStoreService:
    def __init__(self, embeddings=None, persist_directory=None):
        local = (isinstance(embeddings, LocalPolicyEmbeddings) if embeddings is not None
                 else chroma_conf.get("embedding_backend") == "local_lexical")
        collection = chroma_conf["collection_name"] + ("_lexical_v1" if local else "")
        if embeddings is None:
            embeddings = LocalPolicyEmbeddings() if local else EmbeddingsFactory().generator()
        self.local = isinstance(embeddings, LocalPolicyEmbeddings)
        if isinstance(embeddings, OllamaEmbeddings):
            collection += "_ollama_" + hashlib.sha256(embeddings.model.encode()).hexdigest()[:12]
        self.vector_store = Chroma(
            collection_name=collection,
            embedding_function=embeddings,
            persist_directory=persist_directory or get_abs_path(chroma_conf["persist_directory"]),
        )
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=chroma_conf["chunk_size"],
            chunk_overlap=chroma_conf["chunk_overlap"],
        )

    def get_retriever(self, plan: str):
        return self.vector_store.as_retriever(
            search_kwargs={"k": chroma_conf["k"], "filter": {"source": "guide.md"} if plan == "guide" else {"plan": plan}}
        )

    def load_document(self):
        with _INDEX_LOCK:
            self._sync()

    def _sync(self):
        directory = Path(get_abs_path(chroma_conf["data_path"]))
        paths = sorted(directory.glob("*.md"))
        if not paths:
            raise FileNotFoundError(f"未找到 OSHC 保单资料：{directory}")

        # The collection itself records indexed content, so deleting it triggers a rebuild.
        existing_ids = set(self.vector_store.get(include=[])["ids"])
        current_ids = set()
        seen = set()
        pending_docs = []
        pending_ids = []
        for path in paths:
            title, *sections = path.read_text(encoding="utf-8").strip().split("\n## ")
            for section in sections:
                heading, body = section.split("\n", 1)
                document = Document(
                    page_content=f"{heading}\n{body.strip()}",
                    metadata={
                        "title": title.removeprefix("# ").strip(),
                        "section": heading,
                        "plan": "shared" if path.stem in ("guide", "appointment", "billing", "faq") else path.stem,
                        "source": path.name,
                        "section_id": heading.split()[1] if heading.startswith("第 ") else heading,
                        "simulated": True,
                    },
                )
                for index, chunk in enumerate(self.splitter.split_documents([document])):
                    content_key = (chunk.metadata["plan"], chunk.page_content)
                    if content_key in seen:
                        continue
                    seen.add(content_key)
                    fingerprint = repr((path.name, chunk.metadata, index, chunk.page_content))
                    chunk_id = hashlib.sha256(fingerprint.encode()).hexdigest()
                    current_ids.add(chunk_id)
                    if chunk_id not in existing_ids:
                        pending_docs.append(chunk)
                        pending_ids.append(chunk_id)
        if pending_docs:
            self.vector_store.add_documents(pending_docs, ids=pending_ids)
        if stale_ids := existing_ids - current_ids:
            self.vector_store.delete(ids=sorted(stale_ids))
