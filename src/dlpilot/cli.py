from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import uuid

from .agents.orchestrator import AgenticOrchestrator, APPROVAL_DECISIONS, AuditLogger
from .agents.rbac import VALID_ROLES, normalize_role
from .api.server import DeterministicAPIDraftModel
from .data.gold_rules import to_mvp_decision
from .paths import default_audit_path
from .i18n import rationale_tr
from .io.extractor import SUPPORTED_ATTACHMENT_EXTENSIONS, extract_file
from .policy.retriever import HybridPolicyRetriever
from .privacy.masker import PresidioMasker
from .privacy.pseudonymize import generate_map_key, pseudonymize
from .privacy.rewriter import rewrite_for_privacy
from .reporting import finding_summary, to_sarif
from .schema import Channel, ContentEvent, Decision, Label


def _iter_targets(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    if target.is_dir():
        return sorted(
            path for path in target.rglob("*")
            if path.is_file() and path.suffix.lower() in SUPPORTED_ATTACHMENT_EXTENSIONS
        )
    raise FileNotFoundError(f"Target path does not exist: {target}")


def _cmd_scan(args: argparse.Namespace) -> int:
    masker = PresidioMasker(allow_fallback=True)
    retriever = HybridPolicyRetriever()
    audit_logger = AuditLogger(args.audit_log, masker=masker)
    if args.engine == "cpu":
        from .models.cpu_model import CpuDecisionModel
        model = CpuDecisionModel(masker=masker)
    else:
        model = DeterministicAPIDraftModel()
    orchestrator = AgenticOrchestrator(
        model=model,
        retriever=retriever,
        masker=masker,
        audit_logger=audit_logger,
        use_critic=False,
        mask_before_model=True,
        early_stop_on_high_risk=not args.no_early_stop,
        tenant_id=args.tenant_id,
    )

    items: list[tuple[str, Channel, str, bool]] = []
    if args.target == "-":
        stdin_text = sys.stdin.read()
        items.append(("stdin", Channel.EMAIL, stdin_text, args.external))
    else:
        for file_path in _iter_targets(Path(args.target)):
            doc = extract_file(file_path)
            ext_flag = args.external if doc.recipient_external is None else (args.external or doc.recipient_external)
            items.append((str(file_path), doc.channel, doc.text, ext_flag))

    results_out: list[dict] = []
    sarif_scans: list[dict] = []
    blocked_any = False
    role = normalize_role(args.role)
    for source_name, channel, content, is_external in items:
        if not content.strip():
            continue
        event = ContentEvent(
            event_id=f"cli-{uuid.uuid4().hex[:12]}",
            content=content,
            channel=channel,
            sender="cli",
            recipient="cli-target",
            label=Label.SAFE,
            recipient_external=is_external,
            expected_decision=Decision.ESCALATE,
            template_id="cli-scan",
            sender_role=role,
        )
        res = orchestrator.run(event, write_audit=args.write_audit)
        if res.decision in APPROVAL_DECISIONS:
            blocked_any = True
        if args.mode == "abstract":
            redacted = rewrite_for_privacy(content, res.findings, mode="abstract")
        elif args.mode in {"hmac", "partial"}:
            redacted = pseudonymize(content, res.findings, style=args.mode)[0]
        else:
            redacted = res.classification.masked_content
        results_out.append({
            "source": source_name,
            "channel": channel.value,
            "sender_role": role,
            "recipient_external": is_external,
            "decision": res.decision,
            "mvp_decision": to_mvp_decision(res.decision),
            "llm_bypassed": res.llm_bypassed,
            "risk_score": res.risk.score,
            "risk_tier": res.risk.tier,
            "risk_factors": list(res.risk.factors),
            "rationale_tr": rationale_tr(res.rationale),
            "user_risk": res.user_risk,
            "citations": [c.chunk_id for c in res.citations],
            "finding_count": len(res.findings),
            "findings": finding_summary(res.findings),
            "masked_preview": redacted[:400],
        })
        if args.sarif:
            sarif_scans.append({"source": source_name, "content": content,
                                "decision": res.decision, "findings": res.findings})

    if args.sarif:
        args.sarif.parent.mkdir(parents=True, exist_ok=True)
        args.sarif.write_text(
            json.dumps(to_sarif(sarif_scans), ensure_ascii=False, indent=2), encoding="utf-8",
        )

    if args.json:
        print(json.dumps({"results": results_out, "blocked_any": blocked_any}, ensure_ascii=False, indent=2))
    else:
        for row in results_out:
            cites = ",".join(row["citations"]) or "-"
            print(
                f"[{row['decision'].upper():10s} | MVP:{row['mvp_decision']:5s}] "
                f"risk={row['risk_score']:3d} ({row['risk_tier']}) "
                f"findings={row['finding_count']} citations={cites} source={row['source']}"
            )
    return 2 if (blocked_any and args.fail_on_block) else 0


def _load_items(target: str, external: bool) -> list[tuple[str, Channel, str, bool]]:
    path = Path(target)
    items: list[tuple[str, Channel, str, bool]] = []
    if path.suffix.lower() == ".jsonl" and path.is_file():
        # Labelled datasets (data/events.jsonl, data/hard_test_cases.jsonl).
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            items.append((row.get("event_id", "row"), Channel(row.get("channel", "email")),
                          row["content"], bool(row.get("recipient_external", external))))
        return items
    for file_path in _iter_targets(path):
        doc = extract_file(file_path)
        ext_flag = external if doc.recipient_external is None else (external or doc.recipient_external)
        items.append((str(file_path), doc.channel, doc.text, ext_flag))
    return items


def _cmd_simulate(args: argparse.Namespace) -> int:
    """Shadow-run a candidate policy corpus next to the current one.

    Nothing is enforced or written to the audit log; the output lists only
    how many decisions would change and for which sources (no content).
    """
    from .evaluation_history import sha256_file

    masker = PresidioMasker(allow_fallback=True)

    def build(policies: Path | None) -> AgenticOrchestrator:
        return AgenticOrchestrator(
            model=DeterministicAPIDraftModel(),
            retriever=HybridPolicyRetriever(path=policies),
            masker=masker,
            audit_logger=AuditLogger(masker=masker),  # never written: write_audit=False
            use_critic=False,
            mask_before_model=True,
            tenant_id=args.tenant_id,
        )

    current = build(args.current_policies)
    candidate = build(args.candidate_policies)
    role = normalize_role(args.role)
    changes: list[dict] = []
    totals: dict[str, int] = {}
    count = 0
    for source_name, channel, content, is_external in _load_items(args.target, args.external):
        if not content.strip():
            continue
        count += 1
        event = ContentEvent(
            event_id=f"sim-{uuid.uuid4().hex[:12]}", content=content, channel=channel,
            sender="cli", recipient="cli-target", label=Label.SAFE,
            recipient_external=is_external, expected_decision=Decision.ESCALATE,
            template_id="cli-simulate", sender_role=role,
        )
        before = current.run(event, write_audit=False)
        after = candidate.run(event, write_audit=False)
        key = f"{before.decision}->{after.decision}"
        totals[key] = totals.get(key, 0) + 1
        if before.decision != after.decision or args.all:
            changes.append({
                "source": source_name,
                "current": before.decision,
                "candidate": after.decision,
                "current_citations": [c.chunk_id for c in before.citations],
                "candidate_citations": [c.chunk_id for c in after.citations],
            })
    changed = sum(1 for row in changes if row["current"] != row["candidate"])
    default_policy_path = Path(__file__).resolve().parents[2] / "data" / "policies.jsonl"
    report = {
        "policy_sha256": {
            "current": sha256_file(args.current_policies or default_policy_path),
            "candidate": sha256_file(args.candidate_policies),
        },
        "evaluated": count,
        "changed": changed,
        "transitions": dict(sorted(totals.items())),
        "items": changes,
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


def _cmd_verify_audit(args: argparse.Namespace) -> int:
    logger = AuditLogger(args.path)
    report = logger.verify_integrity()
    payload = {
        "path": str(logger.path),
        "valid": report.valid,
        "record_count": report.record_count,
        "broken_index": report.broken_index,
        "broken_event_id": report.broken_event_id,
        "head_hash": report.head_hash,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report.valid else 1


def _cmd_feedback(args: argparse.Namespace) -> int:
    from .feedback import feedback_stats

    logger = AuditLogger(args.path)
    print(json.dumps(feedback_stats(logger.iter_records()), ensure_ascii=False, indent=2))
    return 0


def _cmd_edm_build(args: argparse.Namespace) -> int:
    from .privacy.edm import build_index

    split = lambda raw: [c.strip() for c in (raw or "").split(",") if c.strip()]
    try:
        summary = build_index(args.csv, args.out, primary=split(args.primary), columns=split(args.columns))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    summary["index"] = str(args.out)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _cmd_canary_generate(args: argparse.Namespace) -> int:
    from .privacy.edm import generate_canaries

    try:
        summary = generate_canaries(args.count, args.out, args.index)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    summary["note"] = ("Değerler yalnız bu dosyada açık durur; tuzak belgelere koyduktan sonra dosyayı "
                       "güvenli bir yere taşıyın. Eşleşme = kesin sızıntı (BLOCK + KVKK 72 saat).")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _cmd_mcp_gateway(args: argparse.Namespace) -> int:
    from .integrations.mcp_gateway import run_gateway

    command = list(args.server_command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("error: give the MCP server command after --, e.g. dlpilot mcp-gateway -- python server.py",
              file=sys.stderr)
        return 2
    return run_gateway(command, sender=args.sender, sender_role=normalize_role(args.role),
                       external=not args.internal)


def _cmd_outlook_package(args: argparse.Namespace) -> int:
    from .integrations.outlook_package import ManifestError, build_package

    try:
        archive = build_package(args.url, args.out, args.api)
    except ManifestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"package": str(archive), "url": args.url, "api": args.api or args.url,
                      "guide": "KURULUM.md (zip içinde)"}, ensure_ascii=False, indent=2))
    return 0


def _cmd_outlook_serve(args: argparse.Namespace) -> int:
    from .integrations.outlook_package import ManifestError, serve

    try:
        serve(args.host, args.port, tls=not args.no_tls)
    except (ManifestError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


def _cmd_kvkk(args: argparse.Namespace) -> int:
    from .compliance import incident_status, transfer_register

    logger = AuditLogger(args.path)
    if args.kvkk_command == "transfers":
        rows = transfer_register(logger.iter_records(), args.since)
        if args.csv:
            import csv

            fields = ["timestamp", "event_id", "domain", "country", "basis", "compliant",
                      "reason", "categories", "decision"]
            writer = csv.DictWriter(sys.stdout, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        else:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    items = incident_status(logger.iter_records())
    print(json.dumps(items, ensure_ascii=False, indent=2))
    return 1 if any(item["status"] == "overdue" for item in items) else 0


def _cmd_export(args: argparse.Namespace) -> int:
    from .export import iter_export

    logger = AuditLogger(args.path)
    for line in iter_export(logger.iter_records(), args.format, args.since):
        print(line)
    return 0


def _cmd_fingerprint_build(args: argparse.Namespace) -> int:
    from .privacy.fingerprint import build_fingerprints

    if not args.folder.is_dir():
        print(f"error: {args.folder} is not a folder", file=sys.stderr)
        return 2
    print(json.dumps(build_fingerprints(args.folder, args.out), ensure_ascii=False, indent=2))
    return 0


def _cmd_analyst(args: argparse.Namespace) -> int:
    from .analysts import add_user, load_users

    if args.analyst_command == "list":
        users = load_users()
        print(json.dumps({name: info["role"] for name, info in users.items()}, ensure_ascii=False, indent=2))
        return 0
    import getpass

    password = os.getenv("DLPILOT_NEW_ANALYST_PASSWORD") or getpass.getpass("Parola (en az 10 karakter): ")
    try:
        add_user(args.name, password, args.role)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"{args.name.strip().lower()} ({args.role}) kaydedildi")
    return 0


def _cmd_smtp_filter(args: argparse.Namespace) -> int:
    from .integrations.client import HttpInspector, LocalInspector
    from .integrations.smtp_filter import release, serve

    def hostport(value: str) -> tuple[str, int]:
        host, _, port = value.rpartition(":")
        return host or "127.0.0.1", int(port)

    if args.release:
        release(args.release, hostport(args.relay))
        print(f"{args.release} gönderildi")
        return 0
    inspector = HttpInspector(args.api) if (args.api or os.getenv("DLPILOT_API_URL")) else LocalInspector()
    serve(hostport(args.listen), hostport(args.relay), inspector)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dlpilot", description="DLPilot local DLP CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="Scan a file, directory, or '-' for stdin")
    scan.add_argument("target", help="File path, directory path, or '-' for stdin")
    scan.add_argument("--role", choices=VALID_ROLES, default="general")
    scan.add_argument("--external", action="store_true", help="Treat recipient as external")
    scan.add_argument("--mode", choices=("placeholder", "abstract", "hmac", "partial"), default="placeholder",
                      help="hmac = stable keyed pseudonyms (DLPILOT_PSEUDONYM_KEY); partial = e.g. *******0146")
    scan.add_argument("--tenant-id", default=None)
    scan.add_argument("--engine", choices=("rules", "cpu"), default="rules",
                      help="rules = deterministic engine; cpu = local scikit-learn model (no Ollama, no download)")
    scan.add_argument("--no-early-stop", action="store_true")
    scan.add_argument("--write-audit", action="store_true")
    scan.add_argument("--audit-log", type=Path, default=None)
    scan.add_argument("--fail-on-block", action="store_true", default=True)
    scan.add_argument("--no-fail-on-block", action="store_false", dest="fail_on_block")
    scan.add_argument("--json", action="store_true")
    scan.add_argument("--sarif", type=Path, default=None,
                      help="Write findings as SARIF 2.1.0 (no matched values) for CI code scanning")

    sim = sub.add_parser(
        "simulate",
        help="Shadow-run candidate policies against current ones without enforcing (policy simulation)",
    )
    sim.add_argument("target", help="File, directory or labelled .jsonl dataset")
    sim.add_argument("--candidate-policies", type=Path, required=True)
    sim.add_argument("--current-policies", type=Path, default=None)
    sim.add_argument("--role", choices=VALID_ROLES, default="general")
    sim.add_argument("--external", action="store_true")
    sim.add_argument("--tenant-id", default=None)
    sim.add_argument("--all", action="store_true", help="List unchanged items too")
    sim.add_argument("--output", type=Path, default=None,
                     help="Write the privacy-safe comparison report as JSON")

    edm = sub.add_parser("edm-build", help="Hash a CSV of real records into an Exact Data Match index")
    edm.add_argument("csv", type=Path)
    edm.add_argument("--out", type=Path, required=True)
    edm.add_argument("--primary", default="", help="Comma-separated unique identifier columns (default: auto)")
    edm.add_argument("--columns", default="", help="Comma-separated columns to index (default: all)")

    can = sub.add_parser("canary-generate",
                         help="Create fake TCKN/IBAN canary (honeytoken) records; a match blocks and opens a breach")
    can.add_argument("--count", type=int, default=5, help="How many TCKNs and as many IBANs (1-1000)")
    can.add_argument("--out", type=Path, required=True, help="CSV for the clear values (to plant in decoy documents)")
    can.add_argument("--index", type=Path, default=None,
                     help="Canary hash index (default: DLPILOT_CANARY_INDEX or data/canary_index.json)")

    cpu = sub.add_parser("cpu-train", help="(Re)train the CPU decision model on data/events.jsonl")
    cpu.add_argument("--data", type=Path, default=None)
    cpu.add_argument("--out", type=Path, default=None)

    olp = sub.add_parser("outlook-package", help="Build the downloadable Outlook add-in zip (manifest + files)")
    olp.add_argument("--url", default="https://localhost:8443", help="HTTPS address the add-in files are served from")
    olp.add_argument("--api", default=None, help="DLPilot API address (default: --url)")
    olp.add_argument("--out", type=Path, default=Path("dist"))

    ols = sub.add_parser("outlook-serve", help="Serve the add-in + API over HTTPS (self-signed) for local trials")
    ols.add_argument("--host", default="localhost")
    ols.add_argument("--port", type=int, default=8443)
    ols.add_argument("--no-tls", action="store_true", help="Plain HTTP (test_harness.html only; Outlook needs HTTPS)")

    mcp = sub.add_parser("mcp-gateway", help="stdio MCP proxy: scan tools/call arguments and results")
    mcp.add_argument("--sender", default="mcp-agent", help="Who the calls are attributed to in the audit log")
    mcp.add_argument("--role", choices=VALID_ROLES, default="general")
    mcp.add_argument("--internal", action="store_true", help="Treat the tool server as an internal recipient")
    mcp.add_argument("server_command", nargs=argparse.REMAINDER, help="-- <MCP server command and arguments>")

    kvkk = sub.add_parser("kvkk", help="KVKK Art. 9 transfer register and 72-hour breach clock")
    kvkk_sub = kvkk.add_subparsers(dest="kvkk_command", required=True)
    tr = kvkk_sub.add_parser("transfers", help="List cross-border transfers of personal data")
    tr.add_argument("--since", default=None, help="ISO date/time")
    tr.add_argument("--csv", action="store_true")
    tr.add_argument("--path", type=Path, default=None)
    inc = kvkk_sub.add_parser("incidents", help="Breach incidents and hours left (exit 1 if any overdue)")
    inc.add_argument("--path", type=Path, default=None)

    exp = sub.add_parser("export", help="Export audit records for a SIEM (CEF or ECS JSON lines, no content)")
    exp.add_argument("--format", choices=("ecs", "cef"), default="ecs")
    exp.add_argument("--since", default=None)
    exp.add_argument("--path", type=Path, default=None)

    sub.add_parser("keygen", help="Print a new 32-byte key for DLPILOT_MAP_KEY / DLPILOT_PSEUDONYM_KEY")

    fb = sub.add_parser("feedback", help="Override / false-positive statistics per rule (for tuning)")
    fb.add_argument("--path", type=Path, default=None)

    fp = sub.add_parser("fingerprint-build", help="Fingerprint company template documents (MinHash, no text kept)")
    fp.add_argument("folder", type=Path)
    fp.add_argument("--out", type=Path, required=True)

    an = sub.add_parser("analyst", help="Analyst accounts for the case API (viewer / analyst / admin)")
    an_sub = an.add_subparsers(dest="analyst_command", required=True)
    add = an_sub.add_parser("add", help="Create or reset an account (asks for the password)")
    add.add_argument("name")
    add.add_argument("--role", choices=("viewer", "analyst", "admin"), default="analyst")
    an_sub.add_parser("list", help="List accounts and roles")

    smtp = sub.add_parser("smtp-filter", help="Postfix after-queue content filter (needs aiosmtpd)")
    smtp.add_argument("--listen", default="127.0.0.1:10025")
    smtp.add_argument("--relay", default="127.0.0.1:10026", help="Postfix re-injection listener")
    smtp.add_argument("--api", default=None, help="DLPilot API URL (default: DLPILOT_API_URL or in-process)")
    smtp.add_argument("--release", default=None, metavar="EVENT_ID", help="Send a held message on and exit")

    verify = sub.add_parser("verify-audit", help="Verify SHA-256 hash chain of audit_log.jsonl")
    verify.add_argument("--path", type=Path, default=None)
    analytics = sub.add_parser("analytics", help="Build a privacy-safe audit analytics report")
    analytics.add_argument("--path", type=Path, default=None)
    analytics.add_argument("--since", help="Include records from this ISO date/time")
    analytics.add_argument("--until", help="Include records through this ISO date/time")
    analytics.add_argument("--decision", action="append", default=[])
    analytics.add_argument("--risk-type", action="append", default=[])
    analytics.add_argument("--format", choices=("json", "csv"), default="json")
    analytics.add_argument("--output", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "scan":
        return _cmd_scan(args)
    if args.command == "simulate":
        return _cmd_simulate(args)
    if args.command == "edm-build":
        return _cmd_edm_build(args)
    if args.command == "kvkk":
        return _cmd_kvkk(args)
    if args.command == "canary-generate":
        return _cmd_canary_generate(args)
    if args.command == "mcp-gateway":
        return _cmd_mcp_gateway(args)
    if args.command == "outlook-package":
        return _cmd_outlook_package(args)
    if args.command == "outlook-serve":
        return _cmd_outlook_serve(args)
    if args.command == "cpu-train":
        from .models.cpu_model import train
        print(json.dumps(train(args.data, args.out), ensure_ascii=False, indent=2))
        if args.out:
            print(f"Bu modeli kullanmak için: $env:DLPILOT_CPU_MODEL = \"{args.out}\"", file=sys.stderr)
        return 0
    if args.command == "export":
        return _cmd_export(args)
    if args.command == "keygen":
        print(generate_map_key())
        return 0
    if args.command == "feedback":
        return _cmd_feedback(args)
    if args.command == "verify-audit":
        return _cmd_verify_audit(args)
    if args.command == "analytics":
        from .audit_analytics import analytics_report
        from .paths import default_audit_path
        try:
            source_path = (args.path or default_audit_path()).resolve()
            if args.output and args.output.resolve() == source_path:
                raise ValueError("refusing to overwrite the source audit log")
            report = analytics_report(
                path=args.path,
                decisions=args.decision,
                risk_types=args.risk_type,
                since=args.since,
                until=args.until,
                output_format=args.format,
            )
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(report, encoding="utf-8")
            else:
                print(report, end="")
        except (OSError, ValueError) as exc:
            print(f"analytics: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.command == "fingerprint-build":
        return _cmd_fingerprint_build(args)
    if args.command == "analyst":
        return _cmd_analyst(args)
    if args.command == "smtp-filter":
        return _cmd_smtp_filter(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
