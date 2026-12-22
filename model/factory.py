import os

from langchain_core.embeddings import Embeddings
from langchain_openai import ChatOpenAI

from model.ollama_embeddings import OllamaEmbeddings
from utils.config_handler import chroma_conf, rag_conf


class ChatModelFactory:
    def generator(self) -> ChatOpenAI:
        return ChatOpenAI(
            model=rag_conf["chat_model_name"],
            api_key=os.environ["DASHSCOPE_API_KEY"],
            base_url=os.getenv("DASHSCOPE_BASE_URL") or "https://dashscope.aliyuncs.com/compatible-mode/v1",
        )


class EmbeddingsFactory:
    def generator(self) -> Embeddings:
        if chroma_conf.get("embedding_backend") == "ollama":
            return OllamaEmbeddings(chroma_conf["ollama_model"])

        from langchain_community.embeddings import DashScopeEmbeddings

        return DashScopeEmbeddings(model=rag_conf["embedding_model_name"])
