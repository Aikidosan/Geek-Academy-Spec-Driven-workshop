import json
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
from app.models import (
    ActionTaken,
    Intent,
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
        # Step 1: Classify
        classification = await self._run_classifier(customer_message)

        # Step 2: Policy advice
        advice = await self._run_advisor(customer_message, classification)

        # Step 3: Determine action
        action = self._determine_action(classification, advice)

        # --- Clarification flow: ask once, then re-process ---
        if action == ActionTaken.ClarificationRequested and clarification_callback:
            clarification_q = await self._run_responder(
                customer_message, classification, advice, action
            )
            additional_info = clarification_callback(clarification_q)
            if additional_info:
                # Re-process with combined context (original + clarification)
                combined = (
                    f"{customer_message}\n\n"
                    f"[Additional info from customer]: {additional_info}"
                )
                classification = await self._run_classifier(combined)
                advice = await self._run_advisor(combined, classification)
                action = self._determine_action(classification, advice)
                customer_message = combined  # use combined for response gen

        # Step 4: Generate response
        response_text = await self._run_responder(
            customer_message, classification, advice, action
        )

        # --- Multi-agent collaboration: Reviewer checks the draft ---
        response_text = await self._run_review(
            customer_message, classification, advice, action, response_text
        )

        # --- Human-in-the-loop: approval for refund actions ---
        if action == ActionTaken.RefundTicketCreated and human_approval_callback:
            recommendation = self._build_refund_recommendation(classification, advice)
            approved = human_approval_callback(recommendation, response_text)
            if not approved:
                action = ActionTaken.EscalatedToHuman
                response_text = await self._run_responder(
                    customer_message, classification, advice, action
                )
                response_text = await self._run_review(
                    customer_message, classification, advice, action, response_text
                )

        # Step 5: Assemble result
        return self._assemble_result(
            classification, advice, action, response_text
        )

    def _assemble_result(
        self,
        classification: dict,
        advice: dict,
        action: ActionTaken,
        response_text: str,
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

    async def _run_advisor(self, customer_message: str, classification: dict) -> dict:
        prompt = (
            f"Customer message:\n{customer_message}\n\n"
            f"Classification:\n{json.dumps(classification, indent=2)}"
        )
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
    ) -> str:
        prompt = (
            f"Customer message:\n{customer_message}\n\n"
            f"Classification:\n{json.dumps(classification, indent=2)}\n\n"
            f"Policy advice:\n{json.dumps(advice, indent=2)}\n\n"
            f"Determined action: {action.value}"
        )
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
    def _build_refund_recommendation(classification: dict, advice: dict) -> str:
        policies = advice.get("policy_references", [])
        constraints = advice.get("constraints", [])
        lines = ["REFUND RECOMMENDATION:"]
        lines.append(f"  Intent: {classification.get('intent', 'Unknown')}")
        lines.append(f"  Sentiment: {classification.get('sentiment', 'Unknown')}")
        lines.append(f"  Advisor action: {advice.get('recommended_action', 'Unknown')}")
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
