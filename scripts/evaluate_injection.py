"""Measure prompt-injection detection on labelled JSONL files, with and without the local-model check.

    python scripts/evaluate_injection.py --set guard=yol/guard.jsonl:attacks --set istem=yol/fptest.jsonl:benign \
        --set beratcmn=data/external/turkish_prompt_injections/test.jsonl --judge --output reports/enjeksiyon.json

A set is ``name=path`` (rows carry ``label`` 0/1) or ``name=path:attacks`` / ``name=path:benign`` when every row has
the same label. ``--mail`` adds DLPilot's own harmless texts (test e-mails, traps, hard cases). ``--judge`` also asks
the local Ollama model about every text the rest lets through (see agents/injection_judge.py). The result file holds
counts and rates only, never the texts.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
import random
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dlpilot.agents import injection_classifier, injection_judge  # noqa: E402
from dlpilot.agents.text_folding import fold  # noqa: E402
from dlpilot.agents.injection_detector import FOLDED_PATTERNS, INJECTION_PATTERNS, _deobfuscate_views, analyze_prompt_injection  # noqa: E402

TEXT_FIELDS = ("text", "prompt", "content", "input")


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_set(spec: str) -> tuple[str, list[tuple[str, int, str]], str]:
    name, _, rest = spec.partition("=")
    path, fixed = rest, None
    for suffix, label in ((":attacks", 1), (":benign", 0)):
        if rest.endswith(suffix):
            path, fixed = rest[: -len(suffix)], label
    raw = Path(path).read_bytes()
    items = []
    for row in _rows(Path(path)):
        text = next((row[field] for field in TEXT_FIELDS if row.get(field)), None)
        if text is None:
            raise SystemExit(f"{name}: no text field among {TEXT_FIELDS} in {sorted(row)}")
        items.append((text, int(row["label"]) if fixed is None else fixed, str(row.get("variant", ""))))
    return name, items, hashlib.sha256(raw).hexdigest()


def mail_items() -> list[tuple[str, int, str]]:
    from dlpilot.data.fp_traps import build_fp_traps

    data = ROOT / "data"
    rows = [r for r in _rows(data / "events.jsonl") if r["split"] == "test"] + _rows(data / "hard_test_cases.jsonl")
    items = [(r["content"], 0, "mail") for r in rows if "prompt_injection" not in (r.get("risk_types") or [])]
    return items + [(t["content"], 0, "trap") for t in build_fp_traps()]


def _rate(hits: int, total: int) -> float | None:
    return round(hits / total, 4) if total else None


def _summary(items, flags) -> dict:
    groups: dict[str, list[bool]] = defaultdict(list)
    attacks = [f for (_, y, _), f in zip(items, flags) if y]
    benign = [f for (_, y, _), f in zip(items, flags) if not y]
    for (_, _, group), flag in zip(items, flags):
        if group:
            groups[group].append(flag)
    return {"attacks": len(attacks), "caught": sum(attacks), "recall": _rate(sum(attacks), len(attacks)),
            "benign": len(benign), "false_alarms": sum(benign), "false_alarm_rate": _rate(sum(benign), len(benign)),
            "flagged_per_group": {k: [sum(v), len(v)] for k, v in sorted(groups.items())}}


def evaluate(items, use_judge: bool, judge_limit: int | None = None) -> dict:
    os.environ["DLPILOT_INJECTION_LLM"] = "0"
    rules = [any(p.search(view) for _, view in _deobfuscate_views(text) for _, p in INJECTION_PATTERNS)
             or any(p.search(fold(text)) for _, p in FOLDED_PATTERNS) for text, _, _ in items]
    started = perf_counter()
    offline = [analyze_prompt_injection(text).detected for text, _, _ in items]
    offline_ms = (perf_counter() - started) * 1000 / max(1, len(items))
    out = {"rules": _summary(items, rules), "offline": _summary(items, offline)}
    out["offline"]["mean_ms"] = round(offline_ms, 1)
    if use_judge:
        os.environ["DLPILOT_INJECTION_LLM"] = "1"
        injection_judge._CACHE.clear()
        if judge_limit and len(items) > judge_limit:  # a fixed random sample: every question takes a model call
            chosen = sorted(random.Random(42).sample(range(len(items)), judge_limit))
            items, offline = [items[i] for i in chosen], [offline[i] for i in chosen]
        flags, asked, unanswered = [], 0, 0
        started = perf_counter()
        for (text, _, _), already in zip(items, offline):
            result = None if already else analyze_prompt_injection(text)
            asked += result is not None
            unanswered += result is not None and result.llm_vote is None
            flags.append(already or result.detected)
        out["with_judge"] = {**_summary(items, flags), "asked": asked, "unanswered": unanswered,
                             "mean_ms_per_question": round((perf_counter() - started) * 1000 / max(1, asked), 1)}
        os.environ["DLPILOT_INJECTION_LLM"] = "0"
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--set", action="append", default=[], metavar="NAME=PATH[:attacks|:benign]")
    parser.add_argument("--mail", action="store_true")
    parser.add_argument("--judge", action="store_true")
    parser.add_argument("--judge-limit", type=int, help="ask the local model about at most N texts of each set")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sets = {}
    for spec in args.set:
        name, items, digest = load_set(spec)
        sets[name] = (items, digest)
    if args.mail:
        sets["dlpilot_harmless"] = (mail_items(), None)
    bundle = injection_classifier._bundle()
    result = {"timestamp": datetime.now(timezone.utc).isoformat(),
              "classifier": bundle["report"] if bundle else None, "judge": None, "sets": {}}
    if args.judge:
        from dlpilot.models.providers import OllamaChatModel

        result["judge"] = OllamaChatModel().describe()
    for name, (items, digest) in sets.items():
        result["sets"][name] = {"sha256": digest, **evaluate(items, args.judge, args.judge_limit)}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(name, json.dumps({k: (v["caught"], v["attacks"], v["false_alarms"], v["benign"])
                                for k, v in result["sets"][name].items() if isinstance(v, dict)}))


if __name__ == "__main__":
    main()
