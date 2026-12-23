# DLPilot P0 değerlendirme koşusu (Windows / PowerShell).
# Bu bilgisayarda internet ve Ollama gerekir; bulut ortamında çalıştırılamadı.
#
#   cd "$env:USERPROFILE\OneDrive\Masaüstü\DLPilot"
#   .\scripts\run_p0_evaluation.ps1            # her şey
#   .\scripts\run_p0_evaluation.ps1 -SkipLLM   # Ollama yoksa
param(
    [switch]$SkipLLM,
    [string]$OllamaModel = "gemma4",
    [string]$NerModel = "akdeniz27/bert-base-turkish-cased-ner",
    [string]$InjectionModel = "protectai/deberta-v3-base-prompt-injection-v2"
)
$ErrorActionPreference = "Stop"
# Türkçe karakterler bozulmasın (Windows PowerShell 5.1 konsolu)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"
$py = "$env:USERPROFILE\.venvs\dlpilot\Scripts\python.exe"
$env:PYTHONPATH = "src"

Write-Host "1) Ek paketler (transformers, datasets)" -ForegroundColor Cyan
& $py -m pip install -q -e ".[transformers,external-eval,crypto]"

Write-Host "2) Testler" -ForegroundColor Cyan
& $py -m pytest -q

Write-Host "3) Harici değerlendirme: yalnız sözlük (taban çizgisi)" -ForegroundColor Cyan
Remove-Item Env:DLPILOT_TR_NER_MODEL -ErrorAction SilentlyContinue
Remove-Item Env:DLPILOT_INJECTION_MODEL -ErrorAction SilentlyContinue
& $py scripts/evaluate_external.py --fp-trap `
    --pii BTX24/turkish-privacy-pii-ner --hf-split test --limit 2000 `
    --injection beratcmn/turkish-prompt-injections --add-dlpilot-benign `
    --output reports/external_eval_baseline.json

Write-Host "4) Harici değerlendirme: BERTurk NER + DeBERTa injection" -ForegroundColor Cyan
$env:DLPILOT_TR_NER_MODEL = $NerModel
$env:DLPILOT_INJECTION_MODEL = $InjectionModel
& $py scripts/evaluate_external.py --fp-trap `
    --pii BTX24/turkish-privacy-pii-ner --hf-split test --limit 2000 `
    --injection beratcmn/turkish-prompt-injections --add-dlpilot-benign `
    --output reports/external_eval_transformers.json
# Modeller yalnız bu adım için: sonraki adımlar (red-team dahil) varsayılan ayarla çalışsın.
Remove-Item Env:DLPILOT_TR_NER_MODEL -ErrorAction SilentlyContinue
Remove-Item Env:DLPILOT_INJECTION_MODEL -ErrorAction SilentlyContinue

if (-not $SkipLLM) {
    Write-Host "5) Canlı LLM koşuları (Ollama: $OllamaModel)" -ForegroundColor Cyan
    $env:DLPILOT_MODEL_PROVIDER = "ollama"
    $env:DLPILOT_OLLAMA_MODEL = $OllamaModel
    # Gemma 4 düşünme modunda boş yanıt verebiliyor; 22 Aralık 2026 ölçümü de bu ayarla yapıldı.
    if (-not $env:DLPILOT_OLLAMA_THINK) { $env:DLPILOT_OLLAMA_THINK = "0" }
    & $py scripts/evaluate_week5.py --provider ollama --ablations --hard-cases --pressure --seeds 42,101,2026 `
        --privacy-paradox --privacy-providers ollama --cache "$env:TEMP\dlpilot-ollama-cache.jsonl"
    & $py scripts/generate_eval_report.py

    Write-Host "6) LLM kararı ile insan etiketleri arasındaki uyum" -ForegroundColor Cyan
    & $py scripts/review_labels.py --adjudicate data/label_review/review_huseyin_ayhan.csv data/label_review/review_berkay_kaya.csv
    & $py scripts/review_labels.py --judge-agreement data/label_review/review_huseyin_ayhan.csv data/label_review/review_berkay_kaya.csv
}
Write-Host "7) Çevrimdışı red-team kapısı" -ForegroundColor Cyan
& $py scripts/redteam.py

if (-not $SkipLLM) {
    Write-Host "8) LLM güven kalibrasyonu (Ollama)" -ForegroundColor Cyan
    & $py scripts/calibrate_confidence.py --provider ollama --limit 300
}
Write-Host "9) Benchmark paketi (benchmark/trdlp-email-v1)" -ForegroundColor Cyan
& $py scripts/build_benchmark.py

Write-Host "10) Kural tabanlı NER ve öğrenilmiş NER karşılaştırması" -ForegroundColor Cyan
& $py scripts/evaluate_learned_ner.py --model "ytu-ce-cosmos/modernbert-tr-pii-ner"

Write-Host "Bitti. Sonuçlar: reports/external_eval_*.md, reports/evaluation_summary.md, reports/calibration.md, reports/learned_ner_eval.json, benchmark/trdlp-email-v1" -ForegroundColor Green
