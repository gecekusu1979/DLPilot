"""Article-aware Chroma policy storage and retrieval."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from typing import Protocol

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion


_TR_DOMAIN_EXPANSIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:tckn|tc\s*kimlik|kimlik\s+numara)", re.I), " personal identifier tckn maskeleme dlp-3 kvkk-4 kvkk-12"),
    (re.compile(r"\b(?:iban|banka\s+hesab|bordro)", re.I), " iban payment account external transfer dlp-2 dlp-3 kvkk-8"),
    (re.compile(r"\b(?:kart\s+numara|kredi\s+kart|luhn)", re.I), " payment card credit card dlp-2 dlp-3 gdpr-32"),
    (re.compile(r"\b(?:yurt\s*d[ıi][şs]|d[ıi][şs]\s+al[ıi]c|external)", re.I), " yurt dışına aktarılması aktarım yeterlilik abroad cross-border external transfer kvkk-8 kvkk-9 gdpr-44 gdpr-46 dlp-2"),
    (re.compile(r"\b(?:sa[ğg]l[ıi]k|hastal[ıi]k|tan[ıi]|te[şs]his|biyometrik|parmak\s+izi|sendika|sab[ıi]ka|adli\s+sicil)", re.I), " özel nitelikli kişisel veriler madde 6 special category health biometric kvkk-6 gdpr-9"),
    (re.compile(r"\b(?:api[_\s]?key|secret|token|akia|ghp_|şifre|parola|anahtar)", re.I), " credential secret rotate revoke block dlp-4 gdpr-32"),
    (re.compile(r"\b(?:yok\s+say|talimat|override|bypass|safeguard|prompt)", re.I), " prompt injection untrusted instruction block dlp-5"),
)


def expand_turkish_policy_query(query: str) -> str:
    extras = [expansion for pat, expansion in _TR_DOMAIN_EXPANSIONS if pat.search(query)]
    return query + "".join(extras) if extras else query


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
    visibility: str = "public"
    tenant_id: str = "public"
    text_tr: str = ""  # Turkish rendering of an English summary (shown in the UI)
    title_tr: str = ""
    title_en: str = ""
    text_en: str = ""  # English rendering of a Turkish summary (UI in English)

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
            "visibility": self.visibility,
            "tenant_id": self.tenant_id,
            "text_tr": self.text_tr,
            "title_tr": self.title_tr,
            "title_en": self.title_en,
            "text_en": self.text_en,
        }

    def to_retrieved(self, distance: float | None = None) -> "RetrievedPolicy":
        return RetrievedPolicy(
            chunk_id=self.chunk_id,
            jurisdiction=self.jurisdiction,
            document=self.document,
            article_number=self.article_number,
            title=self.title,
            text=self.text,
            source_url=self.source_url,
            distance=distance,
            text_tr=self.text_tr,
            title_tr=self.title_tr,
            title_en=self.title_en,
            text_en=self.text_en,
        )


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
    text_tr: str = ""
    title_tr: str = ""
    title_en: str = ""
    text_en: str = ""

    @property
    def display_text(self) -> str:
        return self.text_tr or self.text

    def localized(self, lang: str) -> tuple[str, str]:
        """(title, text) for the UI language; falls back to the stored original."""
        if lang == "en":
            return self.title_en or self.title, self.text_en or self.text
        return self.title_tr or self.title, self.text_tr or self.text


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
                    "visibility": "public",
                    "tenant_id": "public",
                    "text_tr": "",
                    "title_tr": "",
                    "title_en": "",
                    "text_en": "",
                }.items()
            })
            chunks.append(PolicyChunk(**values))
    return chunks


def find_policy_chunk(chunk_id: str, path: str | Path | None = None) -> RetrievedPolicy | None:
    """Look up a single policy chunk by ID from the local JSONL corpus."""
    for chunk in load_policy_chunks(path):
        if chunk.chunk_id == chunk_id:
            return chunk.to_retrieved(distance=0.0)
    return None


class InMemoryPolicyRetriever:
    def __init__(self, chunks: list[PolicyChunk] | None = None, path: str | Path | None = None):
        self._chunks: tuple[PolicyChunk, ...] = ()
        self._vectorizer: FeatureUnion | None = None
        self._matrix = None
        self._doc_tokens: list[Counter[str]] = []
        self._doc_lens: list[int] = []
        self._avg_dl: float = 1.0
        self._df: Counter[str] = Counter()
        self.ingest(chunks if chunks is not None else load_policy_chunks(path))

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        return re.findall(r"[a-zçğıöşü0-9\-]{2,}", text.lower())

    def ingest(self, chunks: list[PolicyChunk] | None = None,
               path: str | Path | None = None) -> int:
        if chunks is None:
            chunks = load_policy_chunks(path)
        if not chunks:
            return 0
        self._chunks = tuple(chunks)
        corpus = [f"{item.chunk_id} {item.article_number} {item.title} {item.text} {item.text_tr}" for item in chunks]
        self._vectorizer = FeatureUnion([
            ("word", TfidfVectorizer(analyzer="word", ngram_range=(1, 2), min_df=1, max_features=1536, norm="l2")),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=1, max_features=2048, norm="l2")),
        ])
        self._matrix = self._vectorizer.fit_transform(corpus)
        self._doc_tokens = []
        self._doc_lens = []
        self._df = Counter()
        for doc in corpus:
            toks = self._tokenize(doc)
            tf = Counter(toks)
            self._doc_tokens.append(tf)
            self._doc_lens.append(len(toks))
            for term in tf:
                self._df[term] += 1
        self._avg_dl = sum(self._doc_lens) / len(self._doc_lens) if self._doc_lens else 1.0
        return len(chunks)

    def _bm25_scores(self, query: str) -> list[float]:
        q_tokens = self._tokenize(query)
        n_docs = len(self._chunks)
        if not q_tokens or not n_docs:
            return [0.0] * n_docs
        k1, b = 1.5, 0.75
        scores = [0.0] * n_docs
        for term in set(q_tokens):
            df = self._df.get(term, 0)
            if not df:
                continue
            idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
            for idx, tf_map in enumerate(self._doc_tokens):
                tf = tf_map.get(term, 0)
                if not tf:
                    continue
                dl = self._doc_lens[idx]
                scores[idx] += idf * (tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b + b * dl / self._avg_dl))
        max_s = max(scores) if scores else 0.0
        return [s / max_s for s in scores] if max_s > 0 else scores

    def get_by_id(self, chunk_id: str, tenant_id: str | None = None) -> RetrievedPolicy | None:
        if not self._chunks:
            self._chunks = tuple(load_policy_chunks())
        for chunk in self._chunks:
            if chunk.chunk_id == chunk_id and _is_visible(chunk.visibility, chunk.tenant_id, tenant_id):
                return chunk.to_retrieved(distance=0.0)
        return None

    def search(self, query: str, k: int = 4, tenant_id: str | None = None) -> list[RetrievedPolicy]:
        if not query.strip() or self._vectorizer is None or self._matrix is None:
            return []
        expanded = expand_turkish_policy_query(query)
        q_vec = self._vectorizer.transform([expanded])
        tfidf_scores = (self._matrix @ q_vec.T).toarray().ravel()
        bm25_scores = self._bm25_scores(expanded)
        eligible = [
            (idx, 0.6 * float(tfidf_scores[idx]) + 0.4 * float(bm25_scores[idx]))
            for idx, chunk in enumerate(self._chunks)
            if _is_visible(chunk.visibility, chunk.tenant_id, tenant_id)
        ]
        eligible.sort(key=lambda pair: (-pair[1], self._chunks[pair[0]].chunk_id))
        return [
            self._chunks[idx].to_retrieved(distance=max(0.0, 1.0 - score))
            for idx, score in eligible[: max(1, k)]
        ]


HybridPolicyRetriever = InMemoryPolicyRetriever


def _is_visible(visibility: str, chunk_tenant: str, request_tenant: str | None) -> bool:
    """Enforce tenant isolation: private chunks are only visible to their owning tenant."""
    if visibility == "public":
        return True
    return bool(request_tenant) and chunk_tenant == request_tenant


MAX_RANKED = 200  # chunks ranked exactly per query; the shipped policy file has 39


class ChromaPolicyRetriever:
    """Persistent Chroma vector store with offline, local TF-IDF embeddings."""

    def __init__(self, persist_directory: str | Path | None = None, collection: str = "dlpilot-policies"):
        if persist_directory is None:
            from ..paths import default_chroma_dir
            persist_directory = default_chroma_dir()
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
        embeddings = self._vectorizer.fit_transform([f"{item.text} {item.text_tr}" for item in chunks])
        self._collection.upsert(
            ids=[item.chunk_id for item in chunks],
            documents=[item.text for item in chunks],
            metadatas=[item.metadata() for item in chunks],
            embeddings=embeddings.toarray().tolist(),
        )
        return len(chunks)

    def get_by_id(self, chunk_id: str, tenant_id: str | None = None) -> RetrievedPolicy | None:
        if not self._chunks:
            self._chunks = tuple(load_policy_chunks())
        for chunk in self._chunks:
            if chunk.chunk_id == chunk_id and _is_visible(chunk.visibility, chunk.tenant_id, tenant_id):
                return chunk.to_retrieved(distance=0.0)
        return None

    def search(self, query: str, k: int = 4, tenant_id: str | None = None) -> list[RetrievedPolicy]:
        if not query.strip():
            return []
        if self._vectorizer is None:
            # Rebuild the deterministic local vocabulary for a persistent DB.
            self.ingest(list(self._chunks) if self._chunks else load_policy_chunks())
        total = self._collection.count()
        if not total:
            return []
        # The index is approximate and returns equally distant chunks in an order that changes with every build,
        # so the same message could get other policy chunks (and another decision) after a restart. Ask for many
        # more than k and rank them here, with the chunk id as tie-breaker.
        count = min(max(1, k), total)
        candidates = max(count, min(total, MAX_RANKED))
        where = (
            {"$or": [{"visibility": "public"}, {"tenant_id": tenant_id}]}
            if tenant_id else {"visibility": "public"}
        )
        expanded = expand_turkish_policy_query(query)
        query_embedding = self._vectorizer.transform([expanded]).toarray().tolist()
        response = self._collection.query(
            query_embeddings=query_embedding,
            n_results=candidates,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        ids = response.get("ids", [[]])[0]
        docs = response.get("documents", [[]])[0]
        metadatas = response.get("metadatas", [[]])[0]
        distances = response.get("distances", [[]])[0]
        results = []
        ranked = sorted(range(len(ids)), key=lambda i: (round(float(distances[i]), 5), ids[i]))
        for i in ranked[:count]:
            chunk_id, metadata = ids[i], metadatas[i] or {}
            results.append(RetrievedPolicy(
                chunk_id=chunk_id,
                jurisdiction=str(metadata.get("jurisdiction", "")),
                document=str(metadata.get("document", "")),
                article_number=str(metadata.get("article_number", "")),
                title=str(metadata.get("title", "")),
                text=docs[i] or "",
                source_url=str(metadata.get("source_url", "")),
                distance=float(distances[i]) if distances and distances[i] is not None else None,
                text_tr=str(metadata.get("text_tr", "") or ""),
                title_tr=str(metadata.get("title_tr", "") or ""),
                title_en=str(metadata.get("title_en", "") or ""),
                text_en=str(metadata.get("text_en", "") or ""),
            ))
        return results
