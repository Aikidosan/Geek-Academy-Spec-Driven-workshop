# Tasks: Customer Support Agentic App

**Input**: `.specify/memory/spec.md`, `.specify/memory/plan.md`, `.specify/memory/constitution.md`

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Environment setup and LLM client creation

- [ ] T001 Create `.env` file with Azure OpenAI primary + LM Studio fallback config vars in `support-agent-python/.env`
- [ ] T002 Set up Python venv and install dependencies: `python -m venv .venv && pip install -r requirements.txt`

**Checkpoint**: venv activated, dependencies installed, `.env` configured with at least one LLM provider

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Handbook loading, LLM client with fallback, agent factories — everything user stories depend on

- [ ] T003 Rewrite `_create_client()` in `support-agent-python/app/agent.py` — try Azure OpenAI first, fall back to LM Studio, print which provider is active
- [ ] T004 Add `_load_handbook()` helper in `support-agent-python/app/processor.py` — read `data/support_handbook.md` once at init, store as string
- [ ] T005 Create `create_classifier_agent(client)` in `support-agent-python/app/agent.py` — instructions for JSON output with intent/sentiment/urgency/escalation_triggers/missing_info/reasoning
- [ ] T006 [P] Create `create_policy_advisor_agent(client, handbook_text)` in `support-agent-python/app/agent.py` — full handbook injected, instructions to output JSON with applicable_policies/recommended_action/constraints
- [ ] T007 [P] Create `create_responder_agent(client, tone_guidelines)` in `support-agent-python/app/agent.py` — tone section from handbook, instructions to write customer-facing text
- [ ] T008 Add `_parse_json_response(text)` helper in `support-agent-python/app/processor.py` — strip markdown code fences, parse JSON, return dict or safe fallback

**Checkpoint**: All 3 agents can be instantiated, handbook is loaded, JSON parsing works

---

## Phase 3: User Story 1+2+3 — Core Pipeline (Priority: P1) 🎯 MVP

**Goal**: Classify → advise → respond pipeline handles simple questions, refunds with enough info, and missing-info clarification

- [ ] T009 Rewrite `SupportRequestProcessor.__init__` in `support-agent-python/app/processor.py` — load handbook, create client, create all 3 agents
- [ ] T010 Implement classification step in `process()` — call Classifier agent, parse JSON, extract intent/sentiment/urgency/escalation_triggers/missing_info
- [ ] T011 Implement policy advice step in `process()` — call Policy Advisor agent with message + classification JSON, parse response
- [ ] T012 Implement action routing logic in `process()` — determine `ActionTaken` from classification (escalation → EscalatedToHuman, missing info → ClarificationRequested, refund → RefundTicketCreated, cancellation → CancellationTicketCreated, else → ReplySent)
- [ ] T013 Implement response generation step in `process()` — call Responder agent with message + classification + policy advice + determined action, collect streamed text
- [ ] T014 Assemble `SupportRequestResult` from real agent outputs — intent, sentiment, urgency from classifier; reasoning from classifier + advisor; action from routing; response from responder
- [ ] T015 Remove the placeholder warning line from `main.py` (`"[Placeholder run — see SupportRequestProcessor...]"`)

**Checkpoint**: Run sample request #5 (simple question) → correct Question classification + handbook-accurate answer. Run #1 (refund) → RefundTicketCreated + first-month policy. Run #3 (missing info) → ClarificationRequested.

---

## Phase 4: User Story 4 — Cancellation (Priority: P2)

**Goal**: Cancellation requests handled with correct handbook mechanics

- [ ] T016 Verify classifier outputs `Cancellation` intent for sample request #4 — tune classifier instructions if needed
- [ ] T017 Verify responder references end-of-period access, 90-day data retention, and export tool for cancellation cases

**Checkpoint**: Run sample request #4 (Meera, cancellation) → CancellationTicketCreated + correct policy details

---

## Phase 5: User Story 5+6 — Escalation & Ambiguity (Priority: P2)

**Goal**: Angry/escalation cases routed correctly; ambiguous messages handled gracefully

- [ ] T018 Verify classifier detects escalation triggers for sample requests #6 (repeated issue + chargeback threat) and #7 (explicit manager request)
- [ ] T019 Verify routing sets `EscalatedToHuman` when escalation triggers are present, and responder confirms escalation to the customer
- [ ] T020 Verify classifier handles ambiguous sample request #2 (Jordan) — picks most likely intent, flags remaining ambiguity
- [ ] T021 Tune classifier instructions if escalation or ambiguity detection is unreliable

**Checkpoint**: Run #6 → EscalatedToHuman + angry/high urgency. Run #7 → EscalatedToHuman. Run #2 → sensible classification + clarifying response.

---

## Phase 6: User Story 7 — Complaint/Venting (Priority: P3)

**Goal**: Venting messages with no clear ask get empathetic acknowledgment

- [ ] T022 Verify classifier outputs `Complaint` for sample request #8 (Priya, venting) with no escalation trigger
- [ ] T023 Verify responder produces empathetic acknowledgment without promises or invented solutions

**Checkpoint**: Run #8 → Complaint + Frustrated + ReplySent + empathetic response

---

## Phase 7: Validation & Polish

**Purpose**: End-to-end validation across all 8 sample scenarios

- [ ] T024 Run all 8 sample requests and verify success criteria SC-001 through SC-006
- [ ] T025 Verify no response contains invented policies (SC-005) — spot-check refund, cancellation, and plan feature answers against handbook
- [ ] T026 Verify all reasoning fields contain real steps, not mock/placeholder text (SC-006)
