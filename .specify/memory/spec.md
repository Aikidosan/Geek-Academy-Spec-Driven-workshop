# Feature Specification: Customer Support Agentic App

**Created**: 2026-04-15  
**Status**: Draft  
**Input**: Rough business requests from lab1.md + support handbook policies

## User Scenarios & Testing

### User Story 1 - Simple Question Handling (Priority: P1)

A customer sends a straightforward question (e.g., "Does Basic include API access?"). The system classifies the intent as Question, consults the support handbook, and returns a direct, policy-accurate answer in a friendly tone.

**Why this priority**: The most common case — answering questions correctly using handbook policy is the foundation everything else builds on.

**Independent Test**: Paste sample request #5 (API access question). The response should reference that API access is Premium-only, per the handbook.

**Acceptance Scenarios**:

1. **Given** a customer asks about plan features, **When** the message is processed, **Then** the system classifies intent as `Question`, sentiment as `Neutral`, urgency as `Low`, and returns a handbook-accurate answer about the feature.
2. **Given** a customer asks about cancellation mechanics, **When** the message is processed, **Then** the response explains access-until-end-of-period and 90-day data retention per the handbook.

---

### User Story 2 - Refund Request with Sufficient Info (Priority: P1)

A customer requests a refund and provides enough context (what they were charged, when they signed up, why they want a refund). The system classifies intent as Refund, checks handbook refund rules, and generates a policy-compliant response — approving if within first-month window, or explaining the applicable policy if not.

**Why this priority**: Refunds are the highest-stakes common case. Getting this wrong means either losing money or losing customers.

**Independent Test**: Paste sample request #1 (Alice, Premium, 11 days in). Response should confirm eligibility under the first-month refund policy.

**Acceptance Scenarios**:

1. **Given** a customer signed up within ~30 days and asks for a refund, **When** the message is processed, **Then** intent is `Refund`, action is `RefundTicketCreated`, and the response confirms the refund per first-month policy.
2. **Given** a customer asks for a multi-month retroactive refund ("forgot to cancel"), **When** the message is processed, **Then** the response explains that retroactive refunds aren't available but offers the most recent month as goodwill, per handbook rules.

---

### User Story 3 - Missing Information / Clarification (Priority: P1)

A customer writes a vague message — they mention a charge but give no account details, dates, or amounts. The system detects the ambiguity, classifies intent as best it can, and responds with a polite clarification request instead of guessing at the answer.

**Why this priority**: Required by the constitution (Principle III). Guessing leads to wrong answers and broken trust.

**Independent Test**: Paste sample request #3 (Sam, "charged twice?", no specifics). The system should ask for account info, dates, and amounts instead of processing the refund.

**Acceptance Scenarios**:

1. **Given** a customer says they were charged twice but provides no dates or amounts, **When** the message is processed, **Then** intent is `Refund`, action is `ClarificationRequested`, and the response asks for the missing details.
2. **Given** a customer writes something completely ambiguous, **When** the message is processed, **Then** intent is `Unclear`, action is `ClarificationRequested`, and the response asks a focused question to disambiguate.

---

### User Story 4 - Cancellation Request (Priority: P2)

A customer wants to cancel their plan. The system classifies intent as Cancellation, explains what happens (immediate system cancel, access until end of billing period, 90-day data retention), and mentions the self-serve export tool.

**Why this priority**: Simpler than refunds but still policy-sensitive. Must not try to talk the customer out of it (per handbook).

**Independent Test**: Paste sample request #4 (Meera, Basic, cancellation question). Response should explain end-of-period access and 90-day data retention.

**Acceptance Scenarios**:

1. **Given** a customer asks to cancel, **When** the message is processed, **Then** intent is `Cancellation`, action is `CancellationTicketCreated`, and the response explains the cancellation mechanics per handbook.
2. **Given** a customer asks what happens to their data, **When** the message is processed, **Then** the response mentions 90-day retention and the self-serve export tool.

---

### User Story 5 - Angry/Escalation-Worthy Requests (Priority: P2)

A customer is visibly upset (repeated issue, abusive tone, or explicitly asks for a manager). The system detects high urgency and/or escalation triggers, classifies sentiment as Angry/Frustrated, and flags the case for escalation rather than trying to resolve it directly.

**Why this priority**: Mishandling angry customers damages the brand. Escalation criteria are clearly defined in the handbook.

**Independent Test**: Paste sample request #6 (Rachel, third time, threatening chargeback) or #7 (Thomas, asks for manager). Both should trigger escalation.

**Acceptance Scenarios**:

1. **Given** a customer explicitly asks for a manager, **When** the message is processed, **Then** action is `EscalatedToHuman` and the response acknowledges the request and says a senior team member will follow up.
2. **Given** a customer has contacted support 3+ times about the same issue, **When** the message is processed, **Then** urgency is `High`, action is `EscalatedToHuman`.
3. **Given** a customer mentions chargebacks, lawyers, or regulators, **When** the message is processed, **Then** action is `EscalatedToHuman` immediately — the system does not attempt to resolve.

---

### User Story 6 - Ambiguous/Multi-Intent Messages (Priority: P2)

A customer writes a messy message that could be a refund, a cancellation, or just a question (e.g., "what is going on with my account"). The system classifies the primary intent as best it can, may classify as Unclear, and responds by addressing the most likely need while asking for clarification on remaining ambiguity.

**Why this priority**: The business request specifically calls this out as a common scenario.

**Independent Test**: Paste sample request #2 (Jordan, "what is going on with my account"). Response should address the card decline and ask what they'd like to do.

**Acceptance Scenarios**:

1. **Given** a message that could be refund or cancellation or question, **When** processed, **Then** the system picks the most likely intent, explains what it understood, and asks for clarification on the rest.
2. **Given** a message with no clear ask (venting), **When** processed, **Then** intent is `Complaint`, sentiment is `Frustrated`, and the response empathetically acknowledges without making promises.

---

### User Story 7 - Complaint / Venting with No Clear Ask (Priority: P3)

A customer writes to vent frustration with no actionable request. The system classifies as Complaint, responds empathetically, and offers to help if they have a specific need.

**Why this priority**: Lower frequency, but still needs graceful handling per constitution Principle V.

**Independent Test**: Paste sample request #8 (Priya, "disappointed"). Response should empathize without promising anything or inventing solutions.

**Acceptance Scenarios**:

1. **Given** a customer vents without a specific ask, **When** processed, **Then** intent is `Complaint`, action is `ReplySent`, and the response acknowledges their frustration and invites them to share specifics.

---

### Edge Cases

- What happens when the customer message is empty or just whitespace? → Skip processing (already handled in `main.py`).
- What if the handbook doesn't cover the customer's specific scenario? → Respond honestly ("let me check on that") rather than inventing a policy.
- What if a customer asks about Enterprise tier? → Per handbook, explain it's discontinued and offer to connect with sales.
- What if the customer is asking about someone else's account? → Per handbook, do not share cross-account information.

## Requirements

### Functional Requirements

- **FR-001**: System MUST classify every customer message into one of: `Refund`, `Cancellation`, `Question`, `Complaint`, `Unclear` intents.
- **FR-002**: System MUST assess sentiment as `Neutral`, `Frustrated`, `Angry`, or `Confused` for every message.
- **FR-003**: System MUST assess urgency as `Low`, `Medium`, or `High` for every message.
- **FR-004**: System MUST load and use `data/support_handbook.md` as the sole source of policy truth when generating responses.
- **FR-005**: System MUST NOT invent, hallucinate, or assume company policies, pricing, or feature availability not stated in the handbook.
- **FR-006**: System MUST request clarification (action: `ClarificationRequested`) when the customer message lacks sufficient detail to act on.
- **FR-007**: System MUST escalate (action: `EscalatedToHuman`) when any handbook escalation trigger is detected: explicit manager request, billing dispute >$100, 3+ contacts on same issue, or legal/chargeback language.
- **FR-008**: System MUST produce a complete `SupportRequestResult` for every processed message, including intent, sentiment, urgency, reasoning steps, action taken, customer-facing response, and optional next action.
- **FR-009**: System MUST generate customer-facing responses that acknowledge the customer's situation before providing the answer.
- **FR-010**: System MUST use MAF agents for LLM-powered classification and response generation.
- **FR-011**: System MUST populate the `reasoning` field with actual reasoning steps from the workflow, not hardcoded mock text.

### Key Entities

- **SupportRequestResult**: The output of processing — intent, sentiment, urgency, reasoning, action, response, next action.
- **Support Handbook**: Read-only policy document loaded at startup, injected into agent context.
- **Customer Message**: Raw text input from the console.
- **Agent Pipeline**: Sequence of MAF agents — at minimum a classifier agent and a responder agent.

## Success Criteria

### Measurable Outcomes

- **SC-001**: All 8 sample requests produce a non-mock `SupportRequestResult` with correct intent classification matching the scenario type.
- **SC-002**: Refund and cancellation responses reference specific handbook policies (first-month window, 90-day retention, etc.) — not generic text.
- **SC-003**: Sample request #3 (missing info) triggers a clarification response, not a direct answer.
- **SC-004**: Sample requests #6 and #7 (angry/escalation) trigger `EscalatedToHuman`, not `ReplySent`.
- **SC-005**: No response contains invented policies or features not in the handbook.
- **SC-006**: All reasoning fields contain real processing steps, not placeholder/mock text.

## Assumptions

- Python 3.10+ is available on the developer's machine.
- Primary LLM: Azure OpenAI credentials are configured in `.env` (endpoint, API key, deployment name). Fallback LLM: LM Studio running locally with Gemma 4 31B at `http://localhost:1234/v1`. At least one must be available.
- The support handbook is treated as stable and will not change during development.
- The console is the only UI — no web or API interface needed.
- Sample requests are representative scenarios; the system should handle similar variations, not just exact matches.
- A multi-agent approach (classifier + responder, possibly escalation prep) is the expected pattern, but the exact number of agents is flexible.
