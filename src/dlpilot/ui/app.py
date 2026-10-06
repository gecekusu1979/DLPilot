"""Streamlit UI for local detection, masking, policy evidence and analyst queue."""
from __future__ import annotations

import json
import uuid

import streamlit as st

from ..agents.orchestrator import AgenticOrchestrator, AuditLogger
from ..models.factory import build_chat_model
from ..policy.retriever import ChromaPolicyRetriever, load_policy_chunks
from ..privacy.masker import PresidioMasker
from ..schema import Channel, ContentEvent, Decision, Label


@st.cache_resource
def local_masker():
    return PresidioMasker()


@st.cache_resource
def local_retriever():
    retriever = ChromaPolicyRetriever(persist_directory="data/chroma-ui")
    retriever.ingest(load_policy_chunks())
    return retriever


st.set_page_config(page_title="DLPilot | E-posta DLP", page_icon="🛡️", layout="wide")
st.title("DLPilot — e-posta politika kontrolü")
st.caption("Sentetik ve gerçek giriş metninde hassas veriyi yerelde bulup maskele; karar ve kanıtı incele.")

with st.sidebar:
    st.subheader("Model")
    provider_label = st.selectbox("Karar modeli", ["Yerel Ollama", "Bulut (maskeli metin)"])
    provider = "ollama" if provider_label == "Yerel Ollama" else "cloud"
    st.info("Tespit, maskeleme ve politika araması yerelde yapılır. Bulut seçilirse modele maskelenmiş metin gönderilir.")

left, right = st.columns([3, 1])
with left:
    content = st.text_area("E-posta gövdesi", height=300, placeholder="Konu, ileti gövdesi, imza ve ekten kopyalanmış metni buraya yapıştırın…")
with right:
    recipient = st.text_input("Alıcı", placeholder="recipient@example.test")
    external = st.toggle("Kurum dışı alıcı", value=True)
    channel_value = st.selectbox("Kanal", [item.value for item in Channel], index=0)

try:
    masker = local_masker()
    preview = masker.mask(content) if content.strip() else None
except Exception as exc:
    st.error(f"Yerel Presidio kurulumu kullanılamıyor: {exc}")
    st.stop()

if preview is not None:
    st.subheader("Yerel tespit ve maskeleme önizlemesi")
    if preview.findings:
        findings_view = []
        for item in preview.findings:
            findings_view.append({
                "Tür": item.entity_type,
                "Bulunan değer (yalnız bu yerel ekranda)": content[item.start:item.end],
                "Güven": round(item.score, 3),
            })
        st.dataframe(findings_view, use_container_width=True, hide_index=True)
    else:
        st.success("Tanınan hassas değer yok.")
    st.code(preview.masked_text, language="text")

if st.button("Maskele ve analist onayına gönder", type="primary", disabled=not content.strip()):
    event = ContentEvent(
        event_id=f"ui-{uuid.uuid4().hex[:12]}", content=content,
        channel=Channel(channel_value), sender="ui-input",
        recipient=recipient or "unspecified", label=Label.SENSITIVE if preview and preview.findings else Label.SAFE,
        pii_types=sorted({item.entity_type.lower() for item in (preview.findings if preview else ())}),
        recipient_external=external, expected_decision=Decision.ESCALATE,
        template_id="interactive-ui", risk_types=[],
    )
    try:
        retriever = local_retriever()
        orchestrator = AgenticOrchestrator(
            model=build_chat_model(provider), retriever=retriever,
            masker=masker,
            audit_logger=AuditLogger("data/audit_log.jsonl", masker=masker),
            mask_before_model=True,
        )
        result = orchestrator.run(event, write_audit=True)
        st.subheader("Kanıtlı karar")
        st.metric("Karar", result.decision.upper())
        st.write(masker.mask(result.rationale).masked_text)
        if result.requires_approval:
            st.warning("Karar yerel analist kuyruğuna eklendi: pending_analyst")
        else:
            st.success("Bu kararda insan onayı gerekmiyor.")
        st.write(f"Risk: **{result.risk.tier}** ({result.risk.score}/100)")
        st.write(f"Denetim kaydı: `{result.audit_path}`")
        st.subheader("Atıf yapılan politika maddeleri")
        if result.citations:
            for item in result.citations:
                st.markdown(f"**{item.chunk_id} · Madde {item.article_number} · {item.document}**")
                st.write(item.title)
                st.write(item.text)
                st.caption(item.source_url)
        else:
            st.info("Model bir madde atfetmedi; atıf yokluğu karar kaydında görünür.")
        st.caption(f"Atıflar geçerli: {result.citation_valid} · Model gecikmesi: {result.latency_ms:.0f} ms")
    except Exception as exc:
        st.error(f"Karar akışı başlatılamadı: {type(exc).__name__}: {exc}")

st.caption("Tüm demo kayıtları yerel `data/audit_log.jsonl` dosyasına yazılır. Bu örnek bir kurum politikasını temsil eder; hukuki görüş değildir.")

st.subheader("Analist kuyruğu")
queue_path = "data/audit_log.jsonl"
try:
    with open(queue_path, encoding="utf-8") as stream:
        pending = [
            row for line in stream if line.strip()
            for row in [json.loads(line)]
            if row.get("review_state") == "pending_analyst"
        ]
    if pending:
        st.dataframe([
            {"event_id": row.get("event_id"), "karar": row.get("decision"),
             "risk": row.get("risk_tier"), "tarih": row.get("timestamp"),
             "maddeler": ", ".join(item.get("chunk_id", "")
                                     for item in row.get("citations", []))}
            for row in reversed(pending[-50:])
        ], use_container_width=True, hide_index=True)
    else:
        st.info("Analist bekleyen karar yok.")
except FileNotFoundError:
    st.info("Analist kuyruğu henüz boş.")
