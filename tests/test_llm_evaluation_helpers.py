"""The Ollama run is long: resuming, Critic accounting and prompt exposure must be right."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from dlpilot.models.base import ChatMessage, ModelResponse

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "evaluate_week5.py"


@pytest.fixture(scope="module")
def week5():
    spec = importlib.util.spec_from_file_location("evaluate_week5_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Model:
    provider, model = "ollama", "fake"

    def __init__(self):
        self.calls = 0

    def generate(self, messages, temperature=0.0, max_tokens=700, json_mode=True):
        self.calls += 1
        return ModelResponse(content="{}", provider=self.provider, model=self.model, latency_ms=1500.0)


def test_stopped_run_continues_and_keeps_the_measured_latency(week5, tmp_path):
    cache = tmp_path / "answers.jsonl"
    first = _Model()
    week5.ResumableModel(first, cache).generate([ChatMessage("user", "gizli metin")])
    with cache.open("a", encoding="utf-8") as stream:
        stream.write('{"key": "yarım')  # stopped while writing
    assert "gizli metin" not in cache.read_text(encoding="utf-8")

    second = _Model()
    resumed = week5.ResumableModel(second, cache)
    assert resumed.generate([ChatMessage("user", "gizli metin")]).latency_ms == 1500.0
    assert (second.calls, resumed.replayed_ms) == (0, 1500.0)
    resumed.generate([ChatMessage("user", "başka metin")])
    assert second.calls == 1


def test_critic_effect_separates_good_and_bad_changes(week5):
    gold = ["block", "allow", "mask", "escalate", "allow"]
    pairs = {0: ("allow", "block"), 1: ("allow", "escalate"), 2: ("allow", "block"), 3: ("escalate", "escalate")}
    effect = week5.critic_effect(gold, pairs)
    assert (effect["reviewed_events"], effect["changed"]) == (4, 3)
    assert (effect["changed_to_correct"], effect["changed_from_correct"], effect["changed_wrong_to_wrong"]) == (1, 1, 1)
    final = week5.final_decision_changes(gold, ["allow", "allow", "mask", "block", "allow"],
                                         ["block", "allow", "block", "block", "allow"])
    assert final == {"events": 5, "changed": 2, "changed_to_correct": 1, "changed_from_correct": 1}


def test_prompt_exposure_counts_labelled_values_the_detector_missed(week5):
    class NoFindings:
        def analyze(self, text):
            return ()

    counter = week5.LeakCountingModel(_Model(), NoFindings())
    counter.set_event("no 12345 son", [{"start": 3, "end": 8}])
    counter.generate([ChatMessage("user", "no 12345 son")])
    counter.generate([ChatMessage("user", "no <X_1> son")])
    report = counter.report()
    assert report["detected_sensitive_span_prompt_checks"] == 0
    assert report["gold_sensitive_span_prompt_rate"] == 0.5


def test_readable_decision_survives_a_citation_format_error(week5):
    assert week5.decision_only('{"decision": "Mask", "citations": [{"id": "DLP-3"}]}') == "mask"
    assert week5.decision_only('```json\n{"decision": "block"}\n```') == "block"
    assert week5.decision_only('{"decision": "deny"}') is None
    assert week5.decision_only("") is None
    assert week5.decision_only("[1]") is None
