"""Giả lập Gemini / Chroma / embedding để chạy thử backend mà không cần mạng hay API key."""
import sys, types
from typing import Any, List
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.retrievers import BaseRetriever
from langchain_core.documents import Document

FAIL = {"primary": None}

class EchoChat(BaseChatModel):
    role: str = "primary"
    @property
    def _llm_type(self): return "echo"
    def _generate(self, messages: List[BaseMessage], stop=None, run_manager=None, **kw: Any):
        if FAIL[self.role]:
            raise Exception(FAIL[self.role])
        system = messages[0].content if messages else ""
        last = [m for m in messages if isinstance(m, HumanMessage)][-1].content
        hist = len(messages) - 2
        if system.startswith("Dựa vào lịch sử"):
            out = f"REWRITTEN:{last}"
        elif "Tài liệu:" in system:
            out = f"DOC|hist={hist}|q={last}"
        else:
            out = "0" if "phở" in last.lower() else f"ANSWER|hist={hist}|q={last}"
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=out))])

class FakeRetriever(BaseRetriever):
    def _get_relevant_documents(self, query, *, run_manager=None):
        return [Document(page_content="RAM 16GB khuyến nghị", metadata={"source": "data\\Laptop.pdf", "page": 3})]

class FakeChroma:
    def __init__(self, persist_directory=None, embedding_function=None): pass
    def as_retriever(self, search_kwargs=None): return FakeRetriever()

def install():
    def mod(name, **attrs):
        m = types.ModuleType(name); m.__dict__.update(attrs); sys.modules[name] = m
    mod("langchain_google_genai", ChatGoogleGenerativeAI=lambda **kw: EchoChat())
    mod("langchain_huggingface", HuggingFaceEmbeddings=lambda **kw: None)
    import langchain_community  # noqa
    mod("langchain_community.vectorstores", Chroma=FakeChroma)
