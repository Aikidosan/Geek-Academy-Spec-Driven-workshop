# Implementation Plan: Customer Support Agentic App

**Date**: 2026-04-15 | **Spec**: `.specify/memory/spec.md`

## Summary

Build a multi-agent customer support pipeline using MAF on the existing Python skeleton. The pipeline classifies customer messages (intent, sentiment, urgency), consults the support handbook for policy-grounded responses, and routes to the appropriate action (reply, clarify, escalate). Three MAF agents — Classifier, Policy Advisor, and Responder — form a sequential workflow orchestrated by the existing `SupportRequestProcessor`.

## Technical Context

**Language/Version**: Python 3.10+  
**Primary Dependencies**: agent-framework 1.0.1, agent-framework-openai 1.0.1, python-dotenv  
**LLM Provider**: Primary: Azure OpenAI (Microsoft Foundry); Fallback: local Gemma 4 31B via LM Studio (`http://localhost:1234/v1`)  
**Storage**: N/A (local file read for handbook only)  
**Testing**: Manual testing with sample_requests.md scenarios  
**Target Platform**: Windows console (also works macOS/Linux)  
**Project Type**: Console app (interactive REPL)  
**Constraints**: Responses must be policy-grounded; no invented rules; at least one LLM provider must be available  

## Constitution Check

| Principle | Status | Notes |
|-----------|--------|-------|
| I. Policy-Grounded | ✅ Pass | Handbook loaded and injected into Policy Advisor agent context |
| II. Classification First | ✅ Pass | Classifier agent runs before any response generation |
| III. Clarification Over Guessing | ✅ Pass | Classifier detects missing info; Responder generates clarification |
| IV. Escalation When Required | ✅ Pass | Classifier flags escalation triggers; processor routes to escalation action |
| V. Human-Feeling Output | ✅ Pass | Responder agent instructed on tone; handbook tone guidelines in context |
| VI. Simplicity & Skeleton Preservation | ✅ Pass | Builds on existing files; adds agents, modifies processor; keeps models/UI/renderer |

## Project Structure

### Source Code

```text
support-agent-python/
├── main.py                    # [EXISTING - no changes needed]
├── requirements.txt           # [EXISTING - no changes needed]
├── .env                       # [USER-CREATED - Azure OpenAI credentials]
├── app/
│   ├── __init__.py            # [EXISTING - no changes]
│   ├── agent.py               # [REWRITE] Create 3 specialized MAF agents
│   ├── console_ui.py          # [EXISTING - no changes]
│   ├── models.py              # [EXISTING - no changes, enums/dataclass are correct]
│   ├── processor.py           # [REWRITE] Real orchestration: classify → advise → respond
│   └── renderer.py            # [EXISTING - no changes]
├── data/
│   ├── sample_requests.md     # [EXISTING - test scenarios]
│   └── support_handbook.md    # [EXISTING - policy source, loaded at runtime]
```

**Files to modify**: 2 (`agent.py`, `processor.py`)  
**Files unchanged**: 6 (`main.py`, `models.py`, `console_ui.py`, `renderer.py`, `__init__.py`, `requirements.txt`)

## Architecture

### Agent Design (3 Agents)

#### 1. Classifier Agent
- **Input**: Raw customer message
- **Output**: JSON with intent, sentiment, urgency, missing_info flag, escalation_triggers, reasoning
- **Instructions**: Classify the message. Do NOT respond to the customer. Output structured JSON only. Use strict enum values from models.py.
- **Key behavior**: Detects escalation triggers (manager request, legal language, 3+ contacts, >$100 dispute). Flags when info is missing.

#### 2. Policy Advisor Agent
- **Input**: Customer message + classification result
- **Output**: JSON with applicable_policies, recommended_action, policy_references, constraints
- **Instructions**: Given the classification, identify which handbook policies apply. State what actions are allowed and what is not allowed. Do NOT generate a customer-facing response.
- **Context**: Full support handbook text injected into system prompt.

#### 3. Responder Agent
- **Input**: Customer message + classification + policy advice
- **Output**: Customer-facing response text
- **Instructions**: Write a response following the tone guidelines. Acknowledge the customer's situation first. Only reference policies the advisor identified. If action is clarification, ask for the specific missing details. If escalation, confirm the escalation.
- **Context**: Handbook tone guidelines.

### Processing Pipeline

```
Customer Message
       │
       ▼
┌─────────────┐
│  Classifier  │ → intent, sentiment, urgency, escalation triggers, missing info
│    Agent     │
└──────┬──────┘
       │
       ▼
┌─────────────┐
│   Policy     │ → applicable policies, recommended action, constraints
│   Advisor    │
└──────┬──────┘
       │
       ▼
┌─────────────┐
│  Responder   │ → customer-facing response text
│    Agent     │
└──────┬──────┘
       │
       ▼
  SupportRequestResult (all fields populated from real agent outputs)
```

### Routing Logic (in processor.py)

After classification, the processor determines `ActionTaken`:

| Condition | Action |
|-----------|--------|
| Escalation trigger detected | `EscalatedToHuman` |
| Missing info flagged | `ClarificationRequested` |
| Intent is Refund + sufficient info | `RefundTicketCreated` |
| Intent is Cancellation + sufficient info | `CancellationTicketCreated` |
| All other cases | `ReplySent` |

The Responder agent receives the determined action so it knows what kind of response to write.

### Handbook Loading

- Read `data/support_handbook.md` once at processor init time
- Inject full text into Policy Advisor agent's system prompt
- Inject tone section into Responder agent's system prompt

### JSON Parsing Strategy

- Classifier and Policy Advisor return structured JSON
- Parse with `json.loads()` after stripping markdown code fences if present
- Fallback: if JSON parsing fails, log the raw output and fall back to safe defaults (intent=Unclear, action=EscalatedToHuman) rather than crashing

## Implementation Phases

### Phase 1: Agent Creation (`agent.py`)
1. Create helper `_create_client()` that tries Azure OpenAI first, falls back to LM Studio, and returns `OpenAIChatCompletionClient`
2. Create `create_classifier_agent()` with classification-focused instructions and strict JSON output format
3. Create `create_policy_advisor_agent(handbook_text)` with handbook injected into instructions
4. Create `create_responder_agent(tone_guidelines)` with tone section from handbook
5. Keep `_require_env()` helper as-is

### Phase 2: Orchestration (`processor.py`)
1. Load handbook from `data/support_handbook.md` in `__init__`
2. Create all 3 agents in `__init__`
3. Rewrite `process()`:
   - Call Classifier agent → parse JSON → extract classification
   - Call Policy Advisor agent with message + classification → parse JSON → extract policy advice
   - Determine `ActionTaken` from classification + policy advice
   - Call Responder agent with message + classification + policy advice + action → get response text
   - Assemble `SupportRequestResult` from real values
4. Add JSON parsing helper with fallback handling

### Phase 3: Testing & Validation
1. Run each of the 8 sample requests through the app
2. Verify against success criteria SC-001 through SC-006
3. Confirm refund/cancellation responses reference specific handbook policies
4. Confirm missing-info scenario (#3) triggers clarification
5. Confirm angry/escalation scenarios (#6, #7) trigger escalation

## Risk Mitigations

| Risk | Mitigation |
|------|-----------|
| LLM returns malformed JSON | Strip code fences, retry parse, fall back to safe defaults |
| LLM invents policies | Policy Advisor instructions explicitly prohibit; handbook is the only source |
| Classification is wrong | Reasoning field captures agent's logic for debugging; escalation is the safe fallback |
| Azure OpenAI unavailable | Fall back to local Gemma 4 via LM Studio; log which provider is active |
| LM Studio also unavailable | Clear error message at startup if neither provider works |
| Local LLM quality | Gemma 4 31B is capable but may need clearer prompts than GPT-4; JSON output instructions must be explicit |
