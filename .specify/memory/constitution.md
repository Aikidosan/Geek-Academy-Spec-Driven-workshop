# Customer Support Agentic App Constitution

## Core Principles

### I. Policy-Grounded Responses (NON-NEGOTIABLE)
All responses must be grounded in the support handbook (`data/support_handbook.md`). The system must never invent company rules, policies, pricing, or feature availability. Refund eligibility, cancellation mechanics, plan limits, escalation criteria, and tone guidelines must match what the handbook actually states. If the handbook does not cover a scenario, the system must acknowledge uncertainty rather than fabricate an answer.

### II. Intent Classification First
Every customer message must be classified by intent (Refund, Cancellation, Question, Complaint, Unclear), sentiment (Neutral, Frustrated, Angry, Confused), and urgency (Low, Medium, High) before generating a response. The classification drives which handling path the request follows. No response should be generated without classification.

### III. Clarification Over Guessing
When a customer message lacks sufficient detail to act on (e.g., no account info for a refund, ambiguous intent), the system must request clarification instead of assuming. One clarification round is acceptable; do not enter repeated clarification loops.

### IV. Escalation When Required
The system must escalate (not attempt to resolve) when: the customer explicitly asks for a manager; the billing dispute exceeds $100; the customer has contacted support 3+ times on the same issue; or the message involves legal language, chargebacks, or regulatory mentions. Escalation criteria come from the handbook.

### V. Human-Feeling, Non-Generic Output
Responses must acknowledge what the customer said before jumping to the answer. No generic templates. The tone must be short, human, and empathetic — especially for frustrated or angry customers. The customer should experience one clear support response, not evidence of internal handoffs or multi-agent plumbing.

### VI. Simplicity and Skeleton Preservation
Build on top of the existing Python skeleton structure. Do not over-engineer. Use the existing `SupportRequestResult` model, console UI, and renderer. Add agents and orchestration logic only where needed to fulfill the requirements. Prefer a clear, linear workflow over deeply nested abstractions.

## Technology Constraints

- **Language**: Python 3.10+
- **Agent Framework**: Microsoft Agent Framework (MAF) — `agent-framework` and `agent-framework-openai`
- **LLM Provider (Primary)**: Azure OpenAI via Microsoft Foundry. Configured in `.env`:
  - `AZURE_OPENAI_ENDPOINT` — Foundry endpoint URL
  - `AZURE_OPENAI_API_KEY` — API key
  - `AZURE_OPENAI_DEPLOYMENT_NAME` — deployment/model name
- **LLM Provider (Fallback)**: Local **Gemma 4 31B** via **LM Studio** (`http://localhost:1234/v1`). Used automatically when the primary Azure endpoint is unreachable or `.env` lacks Azure credentials. Configured in `.env`:
  - `FALLBACK_LLM_BASE_URL=http://localhost:1234/v1`
  - `FALLBACK_LLM_API_KEY=lm-studio` (placeholder — LM Studio ignores auth)
  - `FALLBACK_LLM_MODEL=gemma-4-31b` (must match the model loaded in LM Studio)
- **Fallback Strategy**: At startup, try to create the primary (Azure) client. If it fails (missing env vars or connection error), fall back to the local LM Studio client. Log which provider is active. Do not silently switch mid-session.
- **Application Type**: Console app with interactive message input
- **Data Source**: Local `data/support_handbook.md` for policy context; no external databases or APIs
- **Existing Models**: Use the `Intent`, `Sentiment`, `Urgency`, `ActionTaken`, `SupportRequestResult` enums/dataclass from `app/models.py`

## Development Workflow

- Use Spec Kit to refine requirements before coding: constitution → spec → plan → tasks → implement
- Build incrementally: get classification working first, then policy-aware response generation, then escalation/clarification handling
- Test against the sample requests in `data/sample_requests.md` as representative scenarios (not a fixed test suite)
- Keep the support handbook as a read-only input to agents — do not modify it

## Governance

This constitution governs all implementation decisions for the customer support agentic app. When in doubt, refer back to these principles — especially Principle I (policy-grounded) and Principle III (clarification over guessing). Amendments should be documented here with rationale.

**Version**: 1.0.0 | **Ratified**: 2026-04-15 | **Last Amended**: 2026-04-15
