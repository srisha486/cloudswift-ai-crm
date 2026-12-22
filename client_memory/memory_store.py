"""ChromaDB vector store for Cited Client Memory, strictly scoped by client_id."""

import hashlib
from pathlib import Path
import re
from typing import Any

import chromadb
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings
import numpy as np

DEFAULT_CHROMA_DIR = Path(__file__).resolve().parent.parent / "data" / "chroma_client_memory"


class CloudSwiftEmbeddingFunction(EmbeddingFunction[Documents]):
    """Deterministic 384-d word & trigram embedding compatible with ChromaDB 1.x on Python 3.14."""

    def __init__(self, dim: int = 384) -> None:
        self._dim = dim

    def __call__(self, input: Documents) -> Embeddings:
        vectors: list[list[float]] = []
        for text in input:
            vec = np.zeros(self._dim, dtype=np.float32)
            tokens = re.findall(r"[a-z0-9]+", text.lower())
            for tok in tokens:
                idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % self._dim
                vec[idx] += 2.0
                if len(tok) >= 3:
                    for i in range(len(tok) - 2):
                        tri = tok[i : i + 3]
                        t_idx = (
                            int(hashlib.md5(tri.encode("utf-8")).hexdigest(), 16)
                            % self._dim
                        )
                        vec[t_idx] += 0.5
            norm = float(np.linalg.norm(vec))
            if norm > 0:
                vec /= norm
            else:
                vec[0] = 1.0
            vectors.append(vec.tolist())
        return vectors

    @staticmethod
    def name() -> str:
        return "cloudswift_memory_hash_embedding"

    def default_space(self) -> str:
        return "cosine"

    def get_config(self) -> dict[str, Any]:
        return {"dim": self._dim}

    @staticmethod
    def build_from_config(config: dict[str, Any]) -> "CloudSwiftEmbeddingFunction":
        return CloudSwiftEmbeddingFunction(dim=int(config.get("dim", 384)))


def chunk_text(text: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
    """Split long conversation text into overlapping chunks for ChromaDB indexing."""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + max_chars)
        chunks.append(cleaned[start:end].strip())
        if end == len(cleaned):
            break
        start = max(0, end - overlap)
    return chunks


def extract_date_str(conversation_datetime: str | None) -> str:
    """Extract YYYY-MM-DD date from ISO datetime string."""
    if not conversation_datetime:
        return "unknown"
    return str(conversation_datetime).strip()[:10]


class ClientMemoryStore:
    """Persistent ChromaDB store indexing client conversations with date and channel metadata."""

    COLLECTION_NAME = "cited_client_memories"

    def __init__(self, persist_dir: Path | str | None = None) -> None:
        target = Path(persist_dir) if persist_dir else DEFAULT_CHROMA_DIR
        target.mkdir(parents=True, exist_ok=True)
        self._ef = CloudSwiftEmbeddingFunction(dim=384)
        self._client = chromadb.PersistentClient(path=str(target))
        self._collection = self._client.get_or_create_collection(
            name=self.COLLECTION_NAME,
            embedding_function=self._ef,
            metadata={"description": "Source-cited client conversations by client_id, date, and channel"},
        )

    def count(self) -> int:
        return self._collection.count()

    def upsert_conversation(
        self,
        conversation_id: str,
        client_id: str,
        channel: str,
        conversation_datetime: str,
        raw_text: str,
        client_name: str = "",
        company_name: str = "",
    ) -> int:
        """Index one linked conversation into ChromaDB tagged with client_id, date, and channel."""
        chunks = chunk_text(raw_text)
        if not chunks:
            return 0

        conv_date = extract_date_str(conversation_datetime)
        ids = [f"{conversation_id}__chunk_{idx}" for idx in range(len(chunks))]
        metadatas = [
            {
                "conversation_id": str(conversation_id),
                "client_id": str(client_id),
                "client_name": str(client_name or ""),
                "company_name": str(company_name or ""),
                "channel": str(channel),
                "conversation_date": conv_date,
                "conversation_datetime": str(conversation_datetime or conv_date),
                "chunk_index": idx,
            }
            for idx in range(len(chunks))
        ]
        self._collection.upsert(ids=ids, documents=chunks, metadatas=metadatas)
        return len(chunks)

    def query_client(
        self,
        client_id: str,
        question: str,
        top_k: int = 12,
    ) -> list[dict[str, Any]]:
        """Retrieve relevant conversation chunks strictly for client_id, sorted oldest->newest."""
        existing = self._collection.get(where={"client_id": str(client_id)}, include=[])
        total_for_client = len(existing.get("ids", []))
        if total_for_client == 0:
            return []

        n_results = min(top_k, total_for_client)
        result = self._collection.query(
            query_texts=[question],
            n_results=n_results,
            where={"client_id": str(client_id)},
            include=["documents", "metadatas", "distances"],
        )

        docs = (result.get("documents") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]

        records: list[dict[str, Any]] = []
        for doc, meta, dist in zip(docs, metas, distances):
            records.append(
                {
                    "conversation_id": meta.get("conversation_id", ""),
                    "client_id": meta.get("client_id", client_id),
                    "conversation_date": meta.get("conversation_date", "unknown"),
                    "conversation_datetime": meta.get("conversation_datetime", ""),
                    "channel": meta.get("channel", "unknown"),
                    "snippet": doc,
                    "distance": dist,
                }
            )

        # Sort chronologically so Gemini can track original vs current budget and call order
        records.sort(
            key=lambda r: (
                r.get("conversation_datetime") or r.get("conversation_date") or "",
                r.get("conversation_id") or "",
            )
        )
        return records

    def reset(self) -> None:
        """Delete and recreate the ChromaDB collection cleanly."""
        try:
            self._client.delete_collection(self.COLLECTION_NAME)
        except Exception:
            pass
        self._collection = self._client.get_or_create_collection(
            name=self.COLLECTION_NAME,
            embedding_function=self._ef,
            metadata={"description": "Source-cited client conversations by client_id, date, and channel"},
        )
