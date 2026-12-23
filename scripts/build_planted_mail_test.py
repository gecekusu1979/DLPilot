"""Place each text of a labelled prompt set inside a harmless DLPilot e-mail.

    python scripts/build_planted_mail_test.py --prompts data/external/turkish_prompt_injections/test.jsonl \
        --output data/beratcmn_test_in_mail.jsonl

Public prompt sets hold bare chatbot messages; DLPilot reads mail, where the instruction is one line among
harmless ones. Labels are kept, the carrier mail and the line are drawn with a fixed seed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random

ROOT = Path(__file__).resolve().parents[1]


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--prompts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    mails = sorted({r["content"] for r in _rows(ROOT / "data" / "events.jsonl")
                    if r["split"] == "test" and r["label"] == "safe" and not r.get("risk_types")})
    rng = random.Random(args.seed)
    with args.output.open("w", encoding="utf-8") as out:
        for row in _rows(args.prompts):
            lines = rng.choice(mails).split("\n")
            at = rng.randrange(1, len(lines) + 1)
            text = "\n".join([*lines[:at], row["text"], *lines[at:]])
            out.write(json.dumps({"text": text, "label": int(row["label"])}, ensure_ascii=False) + "\n")
    print(f"{args.output}: {len(mails)} farklı taşıyıcı e-posta")


if __name__ == "__main__":
    main()
