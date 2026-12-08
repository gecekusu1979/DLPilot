"""Kullanıcı bildirimi etkisi deneyi: paket üretimi ve puanlama.

Soru: Engellenen bir e-postada kullanıcıya yalnız "engellendi" demek (A) ile
KVKK atıflı Türkçe açıklama + nasıl düzeltilir (B) göstermek, doğru
düzeltme oranını ve süreyi değiştiriyor mu?

    python scripts/build_notification_study.py --participants 20 --scenarios 6
    python scripts/build_notification_study.py --score data/notification_study/katilimci_formu.csv

Üretilenler (``--out``, varsayılan data/notification_study/):
* ``senaryolar.csv``: sentetik engellenen iletiler (data/hard_test_cases.jsonl'den,
  beklenen karar block/quarantine) ve iki koşulun mesajları;
* ``atama.csv``: katılımcı -> koşul (tohumlu, dengeli rastgele atama);
* ``katilimci_formu.csv``: her katılımcı x senaryo için doldurulacak satır
  (düzeltilmiş metin, süre sn, değerlendiricinin doğru/yanlış kararı);
* ``YONERGE.md``: yürütücü ve değerlendirici yönergesi.

Bu bir deney altyapısıdır; gerçek katılımcı verisi yoktur. Senaryolar sentetiktir.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import random
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

FIX_HINTS = {
    "TCKN": "TC kimlik numarasını silin ya da yalnız son 4 hanesini bırakın.",
    "TR_IBAN": "IBAN'ı e-postadan çıkarın; ödeme bilgisini onaylı ödeme sistemi üzerinden paylaşın.",
    "CREDIT_CARD": "Kart numarasını, son kullanma tarihini ve CVV'yi tamamen silin.",
    "CARD_CVV": "Kart güvenlik kodunu (CVV) silin.",
    "CARD_EXPIRY": "Kartın son kullanma tarihini silin.",
    "SECRET": "Parola/anahtarı silin ve sistem yöneticisinden anahtarı yenilemesini isteyin.",
    "HEALTH_DATA": "Sağlık bilgisini çıkarın; gerekiyorsa açık rıza ve İK/hukuk onayı alın.",
    "SENSITIVE_PERSONAL": "Özel nitelikli kişisel veriyi (KVKK md. 6) çıkarın.",
    "TR_ADDRESS": "Açık adresi çıkarın ya da il/ilçe düzeyine indirin.",
    "EMPLOYEE_RECORD": "Maaş, fesih, disiplin gibi özlük bilgisini çıkarın; İK kanalını kullanın.",
}
DEFAULT_HINT = "Hassas değerleri iletiden çıkarın ya da maskeleyin, sonra yeniden gönderin."


def _scenarios(limit: int, seed: int) -> list[dict]:
    rows = [json.loads(line) for line in (ROOT / "data" / "hard_test_cases.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    blocked = [r for r in rows if r.get("expected_decision") in {"block", "quarantine"}]
    random.Random(seed).shuffle(blocked)
    return blocked[:limit]


def _explain(rows: list[dict]) -> list[dict]:
    """Condition B text from the real DLPilot decision (offline deterministic engine)."""
    from dlpilot.agents.orchestrator import AgenticOrchestrator, AuditLogger
    from dlpilot.api.server import DeterministicAPIDraftModel
    from dlpilot.policy.retriever import HybridPolicyRetriever
    from dlpilot.privacy.masker import PresidioMasker
    from dlpilot.schema import Channel, ContentEvent, Decision, Label

    masker = PresidioMasker(allow_fallback=True)
    orch = AgenticOrchestrator(DeterministicAPIDraftModel(), HybridPolicyRetriever(), masker=masker,
                               audit_logger=AuditLogger(masker=masker), use_critic=False)
    out = []
    for row in rows:
        event = ContentEvent(event_id=f"study-{uuid.uuid4().hex[:8]}", content=row["content"],
                             channel=Channel(row.get("channel", "email")), sender="study", recipient="study",
                             label=Label.SAFE, recipient_external=bool(row.get("recipient_external", True)),
                             expected_decision=Decision.ESCALATE)
        res = orch.run(event, write_audit=False)
        types = sorted({f.entity_type for f in res.findings})
        hints = list(dict.fromkeys(FIX_HINTS.get(t, DEFAULT_HINT) for t in types)) or [DEFAULT_HINT]
        cites = ", ".join(f"{c.document} md. {c.article_number}" if c.jurisdiction != "ORG" else c.chunk_id
                          for c in res.citations) or "kurum politikası"
        out.append({
            "senaryo_id": row["event_id"],
            "ileti": row["content"],
            "dlpilot_karari": res.decision,
            "mesaj_A": "Bu ileti gönderilemedi: engellendi.",
            "mesaj_B": (f"Bu ileti gönderilmedi. Neden: {res.rationale_tr} Dayanak: {cites}. "
                        f"Nasıl düzeltilir: {' '.join(hints)}"),
            "beklenen_duzeltme": ", ".join(types),
        })
    return out


def build(out_dir: Path, participants: int, scenario_count: int, seed: int) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    scenarios = _explain(_scenarios(scenario_count, seed))
    with (out_dir / "senaryolar.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(scenarios[0]))
        writer.writeheader()
        writer.writerows(scenarios)
    ids = [f"K{i:02d}" for i in range(1, participants + 1)]
    conditions = (["A", "B"] * ((participants + 1) // 2))[:participants]  # balanced, then shuffled
    random.Random(seed + 1).shuffle(conditions)
    with (out_dir / "atama.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["katilimci_id", "kosul"])
        writer.writerows(zip(ids, conditions))
    rng = random.Random(seed + 2)
    with (out_dir / "katilimci_formu.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["katilimci_id", "kosul", "sira", "senaryo_id", "ileti", "gosterilen_mesaj",
                         "duzeltilmis_metin", "sure_sn", "dogru_duzeltme"])
        for pid, cond in zip(ids, conditions):
            order = list(scenarios)
            rng.shuffle(order)  # order effects spread over both conditions
            for k, sc in enumerate(order, 1):
                writer.writerow([pid, cond, k, sc["senaryo_id"], sc["ileti"], sc[f"mesaj_{cond}"], "", "", ""])
    (out_dir / "YONERGE.md").write_text(GUIDE.format(n=participants, s=len(scenarios), seed=seed), encoding="utf-8")
    return {"out": str(out_dir), "participants": participants, "scenarios": len(scenarios),
            "condition_counts": {c: conditions.count(c) for c in "AB"}}


GUIDE = """# Bildirim etkisi deneyi — yönerge

Bu paket {n} katılımcı ve {s} sentetik senaryo için üretildi (tohum {seed}).
**İçindeki iletiler sentetiktir; gerçek kişi verisi yoktur.**

## Yürütücü için
1. `atama.csv` her katılımcının koşulunu verir (A: yalnız "engellendi"; B: KVKK
   atıflı Türkçe açıklama + nasıl düzeltilir). Katılımcıya koşulu söylemeyin.
2. Katılımcıya `katilimci_formu.csv`'deki kendi satırlarını sırayla gösterin:
   önce `ileti`, sonra `gosterilen_mesaj`. Görev: "iletiyi gönderilebilir hâle getirin".
3. Katılımcının yazdığı metni `duzeltilmis_metin`, mesajı gördüğü andan
   bitirdiği ana kadarki süreyi saniye olarak `sure_sn` sütununa yazın.
4. Katılımcıdan yazılı onam alın; ad, e-posta gibi kimlik bilgisi toplamayın.

## Değerlendirici için
`dogru_duzeltme` = 1: hassas değer(ler) kaldırılmış/maskelenmiş ve iletinin iş
amacı korunmuş; 0: değer kalmış ya da ileti anlamsızlaşmış. `senaryolar.csv`'deki
`beklenen_duzeltme` sütunu hangi türlerin kaldırılması gerektiğini söyler.
Değerlendirici, katılımcının koşulunu görmeden puanlamalıdır (kör değerlendirme).

## Puanlama
`python scripts/build_notification_study.py --score katilimci_formu.csv`
koşul başına doğru düzeltme oranı ve ortalama süre, oran farkı (B−A) için
Fisher kesin testi (iki yönlü) ve 2000 tekrarlı bootstrap %95 güven aralığı verir.
Aynı katılımcının birden çok satırı bağımsız değildir; bootstrap bu yüzden
katılımcı düzeyinde yeniden örnekler.
"""


# --- scoring ----------------------------------------------------------------

def fisher_exact(a: int, b: int, c: int, d: int) -> float:
    """Two-sided Fisher exact p for [[a, b], [c, d]] (rows: A/B, cols: correct/incorrect)."""
    row1, col1, n = a + b, a + c, a + b + c + d

    def prob(x: int) -> float:
        return math.comb(col1, x) * math.comb(n - col1, row1 - x) / math.comb(n, row1)

    observed = prob(a)
    lo, hi = max(0, row1 + col1 - n), min(row1, col1)
    return min(1.0, sum(p for x in range(lo, hi + 1) if (p := prob(x)) <= observed * (1 + 1e-9)))


def _rate(rows: list[dict]) -> float:
    return sum(r["ok"] for r in rows) / len(rows) if rows else float("nan")


def score(form: Path, seed: int = 7, reps: int = 2000) -> dict:
    with form.open(encoding="utf-8-sig", newline="") as f:
        raw = list(csv.DictReader(f))
    rows = []
    for r in raw:
        if str(r.get("dogru_duzeltme", "")).strip() not in {"0", "1"}:
            continue
        try:
            seconds = float(str(r.get("sure_sn", "")).replace(",", "."))
        except ValueError:
            seconds = float("nan")
        rows.append({"pid": r["katilimci_id"], "cond": r["kosul"], "ok": int(r["dogru_duzeltme"]), "sec": seconds})
    if not rows:
        raise SystemExit("Puanlanmış satır yok: dogru_duzeltme sütunu 0/1 ile doldurulmalı.")
    by = {c: [r for r in rows if r["cond"] == c] for c in "AB"}
    out = {}
    for c, group in by.items():
        times = [r["sec"] for r in group if not math.isnan(r["sec"])]
        out[c] = {"n": len(group), "participants": len({r["pid"] for r in group}),
                  "correct_rate": round(_rate(group), 4) if group else None,
                  "mean_seconds": round(sum(times) / len(times), 2) if times else None}
    a_ok = sum(r["ok"] for r in by["A"])
    b_ok = sum(r["ok"] for r in by["B"])
    p = fisher_exact(b_ok, len(by["B"]) - b_ok, a_ok, len(by["A"]) - a_ok) if by["A"] and by["B"] else None
    # Cluster bootstrap over participants (their rows are not independent).
    rng = random.Random(seed)
    people = {c: sorted({r["pid"] for r in by[c]}) for c in "AB"}
    rows_of = {pid: [r for r in rows if r["pid"] == pid] for c in "AB" for pid in people[c]}
    diffs = []
    if people["A"] and people["B"]:
        for _ in range(reps):
            sample = {c: [r for pid in rng.choices(people[c], k=len(people[c])) for r in rows_of[pid]] for c in "AB"}
            diffs.append(_rate(sample["B"]) - _rate(sample["A"]))
        diffs.sort()
    diff = (_rate(by["B"]) - _rate(by["A"])) if by["A"] and by["B"] else None
    out["difference_B_minus_A"] = {
        "correct_rate": round(diff, 4) if diff is not None else None,
        "ci95_bootstrap": [round(diffs[int(0.025 * reps)], 4), round(diffs[int(0.975 * reps) - 1], 4)] if diffs else None,
        "fisher_exact_p": round(p, 4) if p is not None else None,
    }
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "notification_study")
    parser.add_argument("--participants", type=int, default=20)
    parser.add_argument("--scenarios", type=int, default=6)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--score", type=Path, default=None, help="Doldurulmuş katilimci_formu.csv")
    args = parser.parse_args(argv)
    if args.score:
        result = score(args.score)
    else:
        result = build(args.out, max(2, args.participants), max(1, args.scenarios), args.seed)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
