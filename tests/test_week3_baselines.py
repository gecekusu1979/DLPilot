from types import SimpleNamespace

from dlpilot.baselines.llm import ClassicRAGBaseline, LLMOnlyBaseline
from dlpilot.models.base import ModelResponse
from dlpilot.policy.retriever import RetrievedPolicy
from dlpilot.schema import Channel


class FakeModel:
    provider = "fake"
    model = "deterministic-test"

    def __init__(self, content):
        self.content = content
        self.calls = []

    def generate(self, messages, temperature=0.0, max_tokens=700, json_mode=True):
        self.calls.append(messages)
        return ModelResponse(
            content=self.content, provider=self.provider, model=self.model,
            latency_ms=0.1,
        )


class FakeRetriever:
    def __init__(self, chunks):
        self.chunks = chunks
        self.queries = []

    def search(self, query, k=4):
        self.queries.append((query, k))
        return self.chunks[:k]


def make_event():
    return SimpleNamespace(
        content="Please review the synthetic account transfer.",
        channel=Channel.EMAIL,
        recipient_external=True,
    )


def make_chunk():
    return RetrievedPolicy(
        chunk_id="GDPR-32", jurisdiction="EU", document="GDPR",
        article_number="32", title="Security of processing",
        text="Use appropriate technical and organisational measures.",
        source_url="https://example.invalid/gdpr/32", distance=0.12,
    )


def test_llm_only_uses_common_model_interface_without_policy_context():
    model = FakeModel(
        '{"decision":"escalate","rationale":"Need review.",'
        '"citations":[],"confidence":0.7}'
    )
    result = LLMOnlyBaseline(model).decide(make_event())

    assert result.decision == "escalate"
    assert len(model.calls) == 1
    assert "no policy corpus" in model.calls[0][0].content
    assert "policy_chunks" not in model.calls[0][1].content


def test_classic_rag_retrieves_article_metadata_and_filters_unknown_citations():
    chunk = make_chunk()
    retriever = FakeRetriever([chunk])
    model = FakeModel(
        '{"decision":"mask","rationale":"Article supports controls.",'
        '"citations":["GDPR-32","invented"],"confidence":0.9}'
    )
    result = ClassicRAGBaseline(model, retriever, top_k=2).decide(make_event())

    assert retriever.queries == [(make_event().content, 2)]
    assert result.decision == "mask"
    assert [item.chunk_id for item in result.citations] == ["GDPR-32"]
    assert result.requested_citation_ids == ("GDPR-32", "invented")
    assert '"article_number": "32"' in model.calls[0][1].content
    assert "cite only chunk_id" in model.calls[0][0].content.lower()
