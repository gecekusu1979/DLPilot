"""Every interface string in app.py has an English entry; rationales translate; settings persist."""
from __future__ import annotations

import ast
from pathlib import Path
import re

from dlpilot.ui.strings import EN, load_settings, save_settings, translate

APP = Path(__file__).resolve().parents[1] / "src" / "dlpilot" / "ui" / "app.py"
# Module-level tables whose values (or keys) are shown through t().
VALUE_TABLES = {"ENTITY_NAMES", "RISK_TIERS", "USER_RISK_TR", "SAMPLE_GROUPS", "RECORD_TYPES",
                "CONFIDENCE_NAMES", "BATCH_COLUMNS", "state_names", "status_names"}
KEY_TABLES = {"DEMO_PRESETS"}
SEQ_TABLES = {"ENGINES", "DECISION_VIEWS", "REDACT_MODES"}
TURKISH = re.compile(r"[çğıöşüÇĞİÖŞÜ]")


def _ui_strings() -> set[str]:
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "t" and node.args:
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                found.add(arg.value)
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name, value = node.targets[0].id, node.value
            if name in VALUE_TABLES | KEY_TABLES and isinstance(value, ast.Dict):
                for key, val in zip(value.keys, value.values):
                    if name in KEY_TABLES and isinstance(key, ast.Constant):
                        found.add(key.value)
                    if name in VALUE_TABLES and isinstance(val, ast.Constant) and isinstance(val.value, str):
                        found.add(val.value)
            if name == "DECISIONS" and isinstance(value, ast.Dict):
                for val in value.values:
                    found.update(e.value for e in val.elts if isinstance(e, ast.Constant))
            if name in SEQ_TABLES and isinstance(value, ast.Tuple):
                found.update(e.value for e in value.elts if isinstance(e, ast.Constant))
    return {s for s in found if s.strip() and s not in {"-"}}


def test_every_ui_string_has_english():
    missing = sorted(s for s in _ui_strings() if s not in EN)
    assert not missing, missing
    leaks = sorted(k for k, v in EN.items() if TURKISH.search(v))
    assert not leaks, leaks  # English values carry no Turkish letters


def test_theme_labels_and_notices_translate():
    from dlpilot.feedback import feedback_options
    from dlpilot.ui.strings import THEME_LABELS

    assert {translate(v, "en") for v in THEME_LABELS.values()} == {"System", "Light", "Dark"}
    assert translate("Açık", "en") == "Open"  # incident state, not the theme
    for decision in ("mask", "quarantine", "block", "escalate"):
        notice = feedback_options(decision).notice
        parts = [translate(p.strip() + ".", "en") for p in notice.split(".") if p.strip()]
        assert not any(TURKISH.search(p) for p in parts), (decision, parts)


def test_translate_and_fallback():
    assert translate("Politika kontrolünü çalıştır", "en") == "Run policy check"
    assert translate("Politika kontrolünü çalıştır", "tr") == "Politika kontrolünü çalıştır"
    assert translate("Sözlükte olmayan metin", "en") == "Sözlükte olmayan metin"  # falls back to Turkish
    assert translate("{n} hassas değer bulundu", "en", n=3) == "3 sensitive values found"


def test_rationales_have_english_versions():
    from dlpilot.agents.rbac import evaluate_role_policy, evaluate_signal_policy
    from dlpilot.i18n import FACTOR_EN, FACTOR_TR, rationale_en

    texts = [c.rationale for c in evaluate_signal_policy(
        {"unscannable_attachment", "label_gizli", "insider_information"}, {"employee"}, True, "general", "critical")]
    texts += [c.rationale for c in evaluate_signal_policy({"label_hizmete_ozel", "confidential_business"},
                                                          {"employee"}, True, "general", "bulk")]
    texts += [c.rationale for c in evaluate_signal_policy(set(), {"employee"}, False, "general")]
    for ext, role in ((True, "general"), (False, "hr"), (False, "general")):
        texts.append(evaluate_role_policy(role, {"health"}, ext, False, has_kvkk6=True).rationale)
    texts.append("Yerelde etkin gizli anahtar/kimlik bilgisi ve belge içine gömülü güvenilmeyen talimat "
                 "(prompt enjeksiyonu) tespit edildi; model çağrısı atlandı, gönderim durduruldu ve analist "
                 "incelemesi istendi.")
    for text in texts:
        english = rationale_en(text)
        assert not TURKISH.search(english), (text, english)
    assert set(FACTOR_EN) == set(FACTOR_TR)


def test_settings_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("DLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DLPILOT_LANG", "en")
    assert load_settings() == {"lang": "en", "theme": "system"}
    save_settings({"lang": "tr", "theme": "dark"})
    assert load_settings() == {"lang": "tr", "theme": "dark"}


def test_dark_theme_css_and_policy_translations():
    from dlpilot.policy.retriever import load_policy_chunks
    from dlpilot.ui.theme import theme_css

    assert "--dp-paper: #111318" in theme_css("dark")
    assert "prefers-color-scheme: dark" in theme_css("system")
    assert "#111318" not in theme_css("light")
    for chunk in load_policy_chunks():
        retrieved = chunk.to_retrieved()
        title_en, text_en = retrieved.localized("en")
        title_tr, text_tr = retrieved.localized("tr")
        quoted = ("Kişiye Özel", "Hizmete Özel")  # label names quoted as they appear on documents
        english = title_en + text_en
        for name in quoted:
            english = english.replace(name, "")
        assert not TURKISH.search(english), chunk.chunk_id
        assert TURKISH.search(title_tr + text_tr), chunk.chunk_id


def test_codename_list_edit(tmp_path, monkeypatch):
    from dlpilot.privacy.business_secrets import read_codenames, scan_codenames, write_codenames

    file = tmp_path / "names.txt"
    file.write_text("# başlık\n", encoding="utf-8")
    monkeypatch.setenv("DLPILOT_CODENAMES_FILE", str(file))
    assert write_codenames(["Kuzgun", " ", "ab", "Kuzgun", "Martı"]) == ["Kuzgun", "Martı"]
    assert read_codenames() == ["Kuzgun", "Martı"] and file.read_text(encoding="utf-8").startswith("# başlık")
    assert [f.entity_type for f in scan_codenames("KUZGUN dosyası")] == ["PROJECT_CODENAME"]
