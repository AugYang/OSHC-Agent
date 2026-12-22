"""Ollama embeddings for LangChain and Chroma."""

import os

import httpx
from langchain_core.embeddings import Embeddings


class OllamaEmbeddings(Embeddings):
    def __init__(self, model: str):
        self.model = model
        self.url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/") + "/api/embed"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        with httpx.Client(timeout=180, trust_env=False) as client:
            for start in range(0, len(texts), 16):
                batch = texts[start:start + 16]
                response = client.post(self.url, json={"model": self.model, "input": batch})
                response.raise_for_status()
                result = response.json()["embeddings"]
                if len(result) != len(batch):
                    raise ValueError("Ollama returned an unexpected embedding count")
                vectors.extend(result)
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]
