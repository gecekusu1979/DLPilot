# DLPilot Architecture

This document describes the current code paths in `src/dlpilot`. Evaluation
scripts, baselines, and test fixtures are separate from the runtime request
path.

## Component map

```mermaid
flowchart TB
  subgraph Entry["Entry points and integrations"]
    UI["Streamlit UI"]
    CLI["CLI"]
    API["FastAPI REST API"]
    Mail["Outlook / Gmail"]
    SMTP["SMTP filter"]
    Guard["LiteLLM guardrail"]
    MCP["MCP gateway"]
    Inspector["Integration Inspector"]
    Mail --> API
    SMTP --> Inspector
    Guard --> Inspector
    MCP --> Inspector
    Inspector --> API
    Inspector -. "local mode: in-process API" .-> API
  end

  UI --> Event["ContentEvent"]
  CLI --> Event
  API --> Event
  Event --> Orch["AgenticOrchestrator"]

  Orch --> Classify["ContentClassificationAgent"]
  Classify --> Privacy["Local scan and masking<br/>PII · secrets · injection · document signals"]
  Privacy --> Risk["Context and sender risk"]
  Privacy --> Retrieval["PolicyRetrievalAgent"]
  Risk --> Stop{"Canary, secret,<br/>or injection?"}
  Retrieval --> Stop
  Stop -- "yes: block, bypass model" --> Result["AgenticResult"]
  Stop -- "no" --> Draft["PolicyDecisionAgent"]
  Retrieval --> Draft
  Risk --> Draft

  Draft --> Model["Configured ChatModel"]
  Model --> Critic["Optional CriticAgent"]
  Critic --> Floors["Grounding and deterministic policy floors<br/>custom rules · quality · adaptive risk"]
  Draft -. "critic disabled" .-> Floors
  Floors --> Result

  Result --> Audit["Masked audit JSONL"]
  Result --> Review["Analyst review / API response"]

  subgraph LocalData["Local policy and runtime data"]
    Corpus["data/policies.jsonl"]
    Index["In-memory TF-IDF or persistent Chroma"]
    Runtime["Audit, Chroma, and optional indexes<br/>DLPILOT_DATA_DIR"]
    Corpus --> Index
  end
  Index --> Retrieval
  Audit --> Runtime

  subgraph Providers["Model choices"]
    Ollama["Ollama"]
    CPU["CPU / CPU-LLM"]
    Cloud["OpenAI-compatible cloud"]
  end
  Model --> Ollama
  Model --> CPU
  Model --> Cloud
```

## Request lifecycle

1. The UI, CLI, REST API, or an integration creates an event. File inspection
   uses the I/O extractors before the event reaches the decision flow.
2. `AgenticOrchestrator.run()` classifies the content. The local privacy
   pipeline detects and masks supported PII, credentials, prompt-injection
   signals, and document/business signals. It then retrieves policy evidence
   and assesses contextual risk.
3. Canary hits, active secrets, and prompt injections can stop the flow before
   model inference. These paths block the transfer, bypass the model, and
   request analyst review; canary incidents also start the incident workflow.
4. Otherwise, `PolicyDecisionAgent` requests a structured decision using the
   masked content by default, risk facts, and retrieved policy chunks. A
   configured critic can review the draft against the same evidence.
5. Grounding checks, policy floors, custom rules, and optional adaptive risk
   signals can tighten the model decision. The result includes its rationale,
   findings, citations, decision trace, and approval state.
6. Audited requests are written to the local JSONL audit log. Decisions that
   require approval enter the analyst-review flow; adapters return the
   applicable allow, mask, quarantine, block, or escalation outcome.

## Runtime configuration and boundaries

- The API uses a deterministic offline draft model when
  `DLPILOT_MODEL_PROVIDER` is unset. When configured, the model factory supports
  Ollama, CPU, CPU-LLM, and OpenAI-compatible cloud providers. Critic use
  depends on the selected entry point and configuration.
- The Streamlit UI prefers a persistent local Chroma policy index and falls
  back to in-memory retrieval if Chroma is unavailable. The API defaults to
  the in-memory policy retriever.
- Runtime files default to the project `data/` directory. Set
  `DLPILOT_DATA_DIR` to move audit and index data elsewhere.
- The model has no tool execution access. Event content is untrusted input.
  Masking before inference is the default in the main decision flow; cloud
  inference sends data to the configured provider, so only synthetic data
  should be used for cloud evaluation.
- This is a decision-support prototype, not a guarantee that every sensitive
  value will be detected or a production security boundary.

## Source map

| Area | Main implementation |
|---|---|
| Streamlit UI | `src/dlpilot/ui/` |
| REST API and event handling | `src/dlpilot/api/server.py` |
| CLI | `src/dlpilot/cli.py` |
| Shared decision flow and audit | `src/dlpilot/agents/orchestrator.py` |
| Classification and risk | `src/dlpilot/agents/classification.py`, `context_risk.py` |
| Detection and masking | `src/dlpilot/privacy/` |
| Policy retrieval and rules | `src/dlpilot/policy/` |
| Model interface and providers | `src/dlpilot/models/` |
| Mail, LiteLLM, MCP integrations | `src/dlpilot/integrations/` |
| Evaluation and benchmarks | `scripts/`, `src/dlpilot/baselines/`, `tests/` |
