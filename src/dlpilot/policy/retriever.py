"""Article-aware Chroma policy storage and retrieval."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Protocol

from sklearn.feature_extraction.text import TfidfVectorizer


@dataclass(frozen=True)
class PolicyChunk:
    chunk_id: str
    jurisdiction: str
    document: str
    article_number: str
    title: str
    text: str
    source_url: str
    source_type: str
    summary_language: str
    source_revision: str = "unspecified"
    source_language: str = "en"
    text_kind: str = "summary"

    def metadata(self) -> dict[str, str]:
        return {
            "jurisdiction": self.jurisdiction,
            "document": self.document,
            "article_number": self.article_number,
            "title": self.title,
            "source_url": self.source_url,
            "source_type": self.source_type,
            "summary_language": self.summary_language,
            "source_revision": self.source_revision,
            "source_language": self.source_language,
            "text_kind": self.text_kind,
        }


@dataclass(frozen=True)
class RetrievedPolicy:
    chunk_id: str
    jurisdiction: str
    document: str
    article_number: str
    title: str
    text: str
    source_url: str
    distance: float | None = None


class PolicyRetriever(Protocol):
    def search(self, query: str, k: int = 4) -> list[RetrievedPolicy]: ...


def load_policy_chunks(path: str | Path | None = None) -> list[PolicyChunk]:
    if path is None:
        path = Path(__file__).resolve().parents[3] / "data" / "policies.jsonl"
    chunks = []
    with Path(path).open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            raw = json.loads(line)
            required = ("chunk_id", "jurisdiction", "document", "article_number",
                        "title", "text", "source_url", "source_type", "summary_language")
            missing = [key for key in required if not raw.get(key)]
            if missing:
                raise ValueError(f"{path}:{line_number}: missing fields {missing}")
            values = {key: raw[key] for key in required}
            values.update({
                key: raw.get(key, default) for key, default in {
                    "source_revision": "unspecified",
                    "source_language": "en",
                    "text_kind": "summary",
                }.items()
            })
            chunks.append(PolicyChunk(**values))
    return chunks


class ChromaPolicyRetriever:
    """Persistent Chroma vector store with offline, local TF-IDF embeddings."""

    def __init__(self, persist_directory: str | Path = "data/chroma", collection: str = "dlpilot-policies"):
        try:
            import chromadb
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError("Install the RAG extra with `pip install -e .[rag]`") from exc
        self._client = chromadb.PersistentClient(path=str(persist_directory))
        self._collection = self._client.get_or_create_collection(
            name=collection,
            metadata={"hnsw:space": "cosine"},
        )
        self._vectorizer = None
        self._chunks: tuple[PolicyChunk, ...] = ()

    def ingest(self, chunks: list[PolicyChunk] | None = None,
               path: str | Path | None = None) -> int:
        if chunks is None:
            chunks = load_policy_chunks(path)
        if not chunks:
            return 0
        self._vectorizer = TfidfVectorizer(
            analyzer="word", ngram_range=(1, 2), min_df=1,
            max_features=1536, norm="l2",
        )
        self._chunks = tuple(chunks)
        embeddings = self._vectorizer.fit_transform([item.text for item in chunks])
        self._collection.upsert(
            ids=[item.chunk_id for item in chunks],
            documents=[item.text for item in chunks],
            metadatas=[item.metadata() for item in chunks],
            embeddings=embeddings.toarray().tolist(),
        )
        return len(chunks)

    def search(self, query: str, k: int = 4) -> list[RetrievedPolicy]:
        if not query.strip():
            return []
        if self._vectorizer is None:
            # Rebuild the deterministic local vocabulary for a persistent DB.
            self.ingest(list(self._chunks) if self._chunks else load_policy_chunks())
        count = min(max(1, k), self._collection.count())
        if not count:
            return []
        query_embedding = self._vectorizer.transform([query]).toarray().tolist()
        response = self._collection.query(
            query_embeddings=query_embedding,
            n_results=count,
            include=["documents", "metadatas", "distances"],
        )
        ids = response.get("ids", [[]])[0]
        docs = response.get("documents", [[]])[0]
        metadatas = response.get("metadatas", [[]])[0]
        distances = response.get("distances", [[]])[0]
        results = []
        for i, chunk_id in enumerate(ids):
            metadata = metadatas[i] or {}
            results.append(RetrievedPolicy(
                chunk_id=chunk_id,
                jurisdiction=str(metadata.get("jurisdiction", "")),
                document=str(metadata.get("document", "")),
                article_number=str(metadata.get("article_number", "")),
                title=str(metadata.get("title", "")),
                text=docs[i] or "",
                source_url=str(metadata.get("source_url", "")),
                distance=float(distances[i]) if distances and distances[i] is not None else None,
            ))
        return results
