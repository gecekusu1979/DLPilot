"""The same message must get the same policy chunks after every index build."""
import json

import pytest

from dlpilot.paths import DATA_DIR
from dlpilot.policy.retriever import ChromaPolicyRetriever, load_policy_chunks

pytest.importorskip("chromadb")


def test_two_index_builds_return_the_same_chunks_in_the_same_order(tmp_path):
    chunks = load_policy_chunks(DATA_DIR / "policies.jsonl")
    rows = [json.loads(line) for line in (DATA_DIR / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    queries = sorted({row["content"] for row in rows if row["split"] == "test"})
    answers = []
    for name, order in (("a", chunks), ("b", chunks[::-1])):  # insertion order must not matter either
        retriever = ChromaPolicyRetriever(tmp_path / name, collection="dlpilot-repeat")
        retriever.ingest(order)
        answers.append([[item.chunk_id for item in retriever.search(query, k=5)] for query in queries])
    assert answers[0] == answers[1]
    assert all(len(found) == 5 for found in answers[0])


def test_equal_distances_are_ordered_by_chunk_id(tmp_path):
    retriever = ChromaPolicyRetriever(tmp_path, collection="dlpilot-ties")
    retriever.ingest(load_policy_chunks(DATA_DIR / "policies.jsonl"))
    found = retriever.search("zzzz qqqq", k=5)  # no word in common: every chunk is equally far
    assert [item.chunk_id for item in found] == sorted(item.chunk_id for item in found)
