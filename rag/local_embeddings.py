"""Local character n-gram vectors for lexical retrieval of Chinese policy clauses."""

import hashlib
import math
import re

from langchain_core.embeddings import Embeddings


class LocalPolicyEmbeddings(Embeddings):
    def embed_query(self, text: str) -> list[float]:
        counts = {}
        for token in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", text.casefold()):
            for width in (1, 2, 3):
                for start in range(len(token) - width + 1):
                    gram = token[start:start + width].encode()
                    digest = hashlib.blake2s(gram, digest_size=4).digest()
                    slot = int.from_bytes(digest, "little") % 4096
                    counts[slot] = counts.get(slot, 0.0) + width
        vector = [0.0] * 4096
        norm = math.sqrt(sum(counts[i] * counts[i] for i in sorted(counts))) or 1
        for slot, value in counts.items():
            vector[slot] = value / norm
        return vector

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]
