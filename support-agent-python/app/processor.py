import json
import os
import pathlib
import re
from typing import Callable

from app.agent import (
    create_classifier_agent,
    create_client,
    create_policy_advisor_agent,
    create_responder_agent,
    create_reviewer_agent,
)
from app.mcp_client import McpClient
from app.models import (
    ActionTaken,
    Intent,
    McpAction,
    Sentiment,
    SupportRequestResult,
    Urgency,
)

_INTENT_MAP = {v.value.lower(): v for v in Intent}
_SENTIMENT_MAP = {v.value.lower(): v for v in Sentiment}
_URGENCY_MAP = {v.value.lower(): v for v in Urgency}

_ACTION_FROM_ADVISOR = {
    "escalate": ActionTaken.EscalatedToHuman,
    "clarify": ActionTaken.ClarificationRequested,
    "refund_ticket": ActionTaken.RefundTicketCreated,
    "cancellation_ticket": ActionTaken.CancellationTicketCreated,
    "reply": ActionTaken.ReplySent,
}


class SupportRequestProcessor:
    def __init__(self) -> None:
        self._handbook = self._load_handbook()
        client = create_client()
        self._classifier = create_classifier_agent(client)
        self._advisor = create_policy_advisor_agent(client, self._handbook)
        self._responder = create_responder_agent(client)
        self._reviewer = create_reviewer_agent(client, self._handbook)
        self._mcp = McpClient()
        self._mcp_available = bool(os.getenv("MCP_SERVER_URL", "").strip()) or True

    async def process(
        self,
        customer_message: str,
        *,
        human_approval_callback: Callable[[str, str], bool] | None = None,
        clarification_callback: Callable[[str], str | None] | None = None,
    ) -> SupportRequestResult:
        """Process a customer message through the full agent pipeline.

        Args:
            customer_message: The raw customer text.
            human_approval_callback: Called for refund actions. Receives
                (recommendation, response_draft) and returns True to approve,
                False to reject. If None, refunds auto-approve.
            clarification_callback: Called when info is missing. Receives the
                clarification question and returns the customer's additional
                info, or None to skip. If None, clarification is returned
                directly without a second pass.
        """
        mcp_actions: list[McpAction] = []

        # Step 0: Extract email and look up customer via MCP
        email = self._extract_email(customer_message)
        customer_context: dict | None = None
        if email and self._mcp_available:
            customer_context = await self._mcp_lookup_customer(email, mcp_actions)

        # Step 1: Classify
        classification = await self._run_classifier(customer_message)

        # Step 2: Policy advice (enriched with customer data from MCP)
        advice = await self._run_advisor(customer_message, classification, customer_context)

        # Step 2b: If action looks like refund and we have the email, check eligibility via MCP
        rec = advice.get("recommended_action", "").lower().strip()
        refund_eligibility: dict | None = None
        if rec == "refund_ticket" and email and self._mcp_available:
            refund_eligibility = await self._mcp_check_refund_eligibility(email, mcp_actions)
            # Enrich advice with real eligibility data
            if refund_eligibility and not refund_eligibility.get("error"):
                advice = self._enrich_advice_with_eligibility(advice, refund_eligibility)

        # Step 3: Determine action
        action = self._determine_action(classification, advice)

        # --- Clarification flow: ask once, then re-process ---
        if action == ActionTaken.ClarificationRequested and clarification_callback:
            clarification_q = await self._run_responder(
                customer_message, classification, advice, action, customer_context
            )
            additional_info = clarification_callback(clarification_q)
            if additional_info:
                # Re-process with combined context (original + clarification)
                combined = (
                    f"{customer_message}\n\n"
                    f"[Additional info from customer]: {additional_info}"
                )
                email = self._extract_email(combined) or email
                classification = await self._run_classifier(combined)
                advice = await self._run_advisor(combined, classification, customer_context)
                action = self._determine_action(classification, advice)
                customer_message = combined  # use combined for response gen

        # Step 4: Generate response (enriched with customer context)
        response_text = await self._run_responder(
            customer_message, classification, advice, action, customer_context
        )

        # --- Multi-agent collaboration: Reviewer checks the draft ---
        response_text = await self._run_review(
            customer_message, classification, advice, action, response_text
        )

        # --- Human-in-the-loop: approval for refund actions ---
        if action == ActionTaken.RefundTicketCreated and human_approval_callback:
            recommendation = self._build_refund_recommendation(
                classification, advice, refund_eligibility
            )
            approved = human_approval_callback(recommendation, response_text)
            if approved and email and self._mcp_available:
                # Execute refund via MCP
                amount = self._extract_refund_amount(customer_context, refund_eligibility)
                await self._mcp_request_refund(
                    email, amount, classification.get("intent", "Refund"), mcp_actions
                )
            elif not approved:
                action = ActionTaken.EscalatedToHuman
                if email and self._mcp_available:
                    await self._mcp_create_ticket(
                        email, "Refund rejected — escalation",
                        "Human operator rejected refund; escalating to senior team.",
                        "escalation", mcp_actions,
                    )
                response_text = await self._run_responder(
                    customer_message, classification, advice, action, customer_context
                )
                response_text = await self._run_review(
                    customer_message, classification, advice, action, response_text
                )

        # --- MCP ticket creation for escalation/cancellation ---
        if email and self._mcp_available and action in (
            ActionTaken.EscalatedToHuman,
            ActionTaken.CancellationTicketCreated,
        ):
            ticket_type = (
                "escalation" if action == ActionTaken.EscalatedToHuman else "cancellation"
            )
            # Only create if we haven't already (refund-rejection path creates one above)
            if not any(a.tool == "create_support_ticket" for a in mcp_actions):
                await self._mcp_create_ticket(
                    email,
                    f"{classification.get('intent', 'Support')} — {action.value}",
                    customer_message[:500],
                    ticket_type,
                    mcp_actions,
                )

        # Step 5: Assemble result
        return self._assemble_result(
            classification, advice, action, response_text, mcp_actions
        )

    def _assemble_result(
        self,
        classification: dict,
        advice: dict,
        action: ActionTaken,
        response_text: str,
        mcp_actions: list[McpAction] | None = None,
    ) -> SupportRequestResult:
        intent = _INTENT_MAP.get(classification.get("intent", "").lower(), Intent.Unclear)
        sentiment = _SENTIMENT_MAP.get(
            classification.get("sentiment", "").lower(), Sentiment.Neutral
        )
        urgency = _URGENCY_MAP.get(classification.get("urgency", "").lower(), Urgency.Low)

        reasoning = classification.get("reasoning", [])
        if isinstance(reasoning, str):
            reasoning = [reasoning]
        advisor_policies = advice.get("applicable_policies", [])
        if isinstance(advisor_policies, str):
            advisor_policies = [advisor_policies]
        all_reasoning = reasoning + [f"Policy: {p}" for p in advisor_policies]

        next_action = advice.get("recommended_action")

        return SupportRequestResult(
            intent=intent,
            sentiment=sentiment,
            urgency=urgency,
            reasoning=all_reasoning,
            action_taken=action,
            customer_facing_response=response_text,
            recommended_next_action=next_action,
            mcp_actions=mcp_actions or None,
        )

    async def _run_classifier(self, customer_message: str) -> dict:
        prompt = f"Classify this customer support message:\n\n{customer_message}"
        text = await self._call_agent(self._classifier, prompt)
        return self._parse_json(text, fallback={
            "intent": "Unclear",
            "sentiment": "Neutral",
            "urgency": "Medium",
            "escalation_triggers": [],
            "missing_info": False,
            "reasoning": ["Classification parsing failed — falling back to safe defaults."],
        })

    async def _run_advisor(self, customer_message: str, classification: dict, customer_context: dict | None = None) -> dict:
        prompt = (
            f"Customer message:\n{customer_message}\n\n"
            f"Classification:\n{json.dumps(classification, indent=2)}"
        )
        if customer_context:
            prompt += f"\n\nCustomer account data (from CRM lookup):\n{json.dumps(customer_context, indent=2)}"
        text = await self._call_agent(self._advisor, prompt)
        return self._parse_json(text, fallback={
            "applicable_policies": [],
            "recommended_action": "escalate",
            "policy_references": [],
            "constraints": ["Policy advice parsing failed — escalating to be safe."],
        })

    async def _run_responder(
        self,
        customer_message: str,
        classification: dict,
        advice: dict,
        action: ActionTaken,
        customer_context: dict | None = None,
    ) -> str:
        prompt = (
            f"Customer message:\n{customer_message}\n\n"
            f"Classification:\n{json.dumps(classification, indent=2)}\n\n"
            f"Policy advice:\n{json.dumps(advice, indent=2)}\n\n"
            f"Determined action: {action.value}"
        )
        if customer_context:
            prompt += f"\n\nCustomer account data:\n{json.dumps(customer_context, indent=2)}"
        return await self._call_agent(self._responder, prompt)

    async def _run_review(
        self,
        customer_message: str,
        classification: dict,
        advice: dict,
        action: ActionTaken,
        draft_response: str,
    ) -> str:
        """Reviewer agent checks the draft. Returns revised text if needed."""
        prompt = (
            f"Customer message:\n{customer_message}\n\n"
            f"Classification:\n{json.dumps(classification, indent=2)}\n\n"
            f"Policy advice:\n{json.dumps(advice, indent=2)}\n\n"
            f"Determined action: {action.value}\n\n"
            f"Draft response to review:\n{draft_response}"
        )
        text = await self._call_agent(self._reviewer, prompt)
        review = self._parse_json(text, fallback={"approved": True})

        if review.get("approved"):
            return draft_response

        revised = review.get("revised_response")
        if revised and isinstance(revised, str) and revised.strip():
            return revised.strip()

        return draft_response

    @staticmethod
    def _build_refund_recommendation(
        classification: dict, advice: dict, refund_eligibility: dict | None = None
    ) -> str:
        policies = advice.get("policy_references", [])
        constraints = advice.get("constraints", [])
        lines = ["REFUND RECOMMENDATION:"]
        lines.append(f"  Intent: {classification.get('intent', 'Unknown')}")
        lines.append(f"  Sentiment: {classification.get('sentiment', 'Unknown')}")
        lines.append(f"  Advisor action: {advice.get('recommended_action', 'Unknown')}")
        if refund_eligibility and not refund_eligibility.get("error"):
            lines.append(f"  MCP Eligibility: {'Eligible' if refund_eligibility.get('eligible') else 'Not eligible'}")
            lines.append(f"  Reason: {refund_eligibility.get('reason', 'N/A')}")
            for note in refund_eligibility.get("policy_notes", []):
                lines.append(f"    - {note}")
        if policies:
            lines.append("  Applicable policies:")
            for p in policies:
                lines.append(f"    - {p}")
        if constraints:
            lines.append("  Constraints:")
            for c in constraints:
                lines.append(f"    - {c}")
        return "\n".join(lines)

    def _determine_action(self, classification: dict, advice: dict) -> ActionTaken:
        triggers = classification.get("escalation_triggers", [])
        if triggers:
            return ActionTaken.EscalatedToHuman

        if classification.get("missing_info"):
            return ActionTaken.ClarificationRequested

        rec = advice.get("recommended_action", "reply").lower().strip()
        return _ACTION_FROM_ADVISOR.get(rec, ActionTaken.ReplySent)

    async def _call_agent(self, agent, prompt: str) -> str:
        session = agent.create_session()
        chunks: list[str] = []
        async for update in agent.run(prompt, session=session, stream=True):
            if getattr(update, "text", None):
                chunks.append(update.text)
        return "".join(chunks).strip()

    @staticmethod
    def _parse_json(text: str, fallback: dict) -> dict:
        cleaned = re.sub(r"^```(?:json)?\s*", "", text.strip())
        cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            result = json.loads(cleaned)
            if isinstance(result, dict):
                return result
        except (json.JSONDecodeError, ValueError):
            pass
        return fallback

    @staticmethod
    def _load_handbook() -> str:
        handbook_path = pathlib.Path(__file__).parent.parent / "data" / "support_handbook.md"
        if not handbook_path.exists():
            raise RuntimeError(f"Support handbook not found at {handbook_path}")
        return handbook_path.read_text(encoding="utf-8")

    # ------------------------------------------------------------------
    # MCP integration helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_email(text: str) -> str | None:
        """Extract first email address from the customer message."""
        match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
        return match.group(0) if match else None

    async def _mcp_lookup_customer(
        self, email: str, mcp_actions: list[McpAction]
    ) -> dict | None:
        """Look up customer via MCP. Returns customer dict or None."""
        print(f"[MCP] Looking up customer: {email}")
        result = await self._mcp.call_tool("lookup_customer", {"email": email})
        if result.get("error"):
            print(f"[MCP] lookup_customer failed: {result['error']}")
            return None
        if result.get("found"):
            customer = result.get("customer", {})
            mcp_actions.append(McpAction(
                tool="lookup_customer",
                result_summary=f"Found: {customer.get('customer_name', '?')} ({customer.get('plan', '?')} plan, {customer.get('account_status', '?')})",
            ))
            return customer
        mcp_actions.append(McpAction(
            tool="lookup_customer",
            result_summary=f"No customer found for {email}",
        ))
        return None

    async def _mcp_check_refund_eligibility(
        self, email: str, mcp_actions: list[McpAction]
    ) -> dict | None:
        """Check refund eligibility via MCP."""
        print(f"[MCP] Checking refund eligibility for: {email}")
        result = await self._mcp.call_tool("check_refund_eligibility", {"email": email})
        if result.get("error"):
            print(f"[MCP] check_refund_eligibility failed: {result['error']}")
            return None
        eligible = result.get("eligible", False)
        reason = result.get("reason", "N/A")
        mcp_actions.append(McpAction(
            tool="check_refund_eligibility",
            result_summary=f"{'Eligible' if eligible else 'Not eligible'} — {reason}",
        ))
        return result

    async def _mcp_request_refund(
        self, email: str, amount: float, reason: str, mcp_actions: list[McpAction]
    ) -> dict | None:
        """Submit refund request via MCP."""
        print(f"[MCP] Requesting refund: ${amount:.2f} for {email}")
        result = await self._mcp.call_tool("request_refund", {
            "customer_email": email,
            "amount": amount,
            "reason": reason,
        })
        if result.get("error") or not result.get("success"):
            err = result.get("error", result.get("error", "Unknown error"))
            print(f"[MCP] request_refund failed: {err}")
            return None
        refund = result.get("refund", {})
        mcp_actions.append(McpAction(
            tool="request_refund",
            result_summary=f"Ticket #{refund.get('ticket_id', '?')} — ${amount:.2f} refund pending",
        ))
        return result

    async def _mcp_create_ticket(
        self, email: str, subject: str, description: str,
        ticket_type: str, mcp_actions: list[McpAction],
    ) -> dict | None:
        """Create a support ticket via MCP."""
        print(f"[MCP] Creating {ticket_type} ticket for {email}")
        result = await self._mcp.call_tool("create_support_ticket", {
            "customer_email": email,
            "subject": subject,
            "description": description,
            "ticket_type": ticket_type,
        })
        if result.get("error") or not result.get("success"):
            err = result.get("error", "Unknown error")
            print(f"[MCP] create_support_ticket failed: {err}")
            return None
        ticket = result.get("ticket", {})
        mcp_actions.append(McpAction(
            tool="create_support_ticket",
            result_summary=f"Ticket #{ticket.get('ticket_id', '?')} ({ticket_type}) created",
        ))
        return result

    @staticmethod
    def _enrich_advice_with_eligibility(advice: dict, eligibility: dict) -> dict:
        """Merge MCP refund eligibility data into the advisor's output."""
        advice = dict(advice)  # shallow copy
        notes = eligibility.get("policy_notes", [])
        existing = advice.get("policy_references", [])
        advice["policy_references"] = existing + [f"[MCP] {n}" for n in notes]
        if not eligibility.get("eligible"):
            advice["recommended_action"] = "escalate"
            advice.setdefault("constraints", []).append(
                f"[MCP] Refund not eligible: {eligibility.get('reason', 'unknown')}"
            )
        return advice

    @staticmethod
    def _extract_refund_amount(
        customer_context: dict | None, refund_eligibility: dict | None
    ) -> float:
        """Best-effort extraction of the refund amount."""
        if refund_eligibility:
            summary = refund_eligibility.get("customer_summary", {})
            amount = summary.get("last_charge_amount")
            if amount and amount > 0:
                return float(amount)
        if customer_context:
            amount = customer_context.get("last_charge_amount")
            if amount and amount > 0:
                return float(amount)
        return 0.0
