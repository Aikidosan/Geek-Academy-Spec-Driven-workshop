import os

from agent_framework import Agent
from agent_framework.anthropic import AnthropicClient
from agent_framework.openai import OpenAIChatCompletionClient


def create_client() -> OpenAIChatCompletionClient | AnthropicClient:
    """Create an LLM client. Tries Azure OpenAI → Anthropic Claude → local LM Studio."""
    # 1. Azure OpenAI
    azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "").strip()
    azure_key = os.getenv("AZURE_OPENAI_API_KEY", "").strip()
    azure_model = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "").strip()

    if azure_endpoint and azure_key and azure_model:
        print("[LLM] Using Azure OpenAI")
        return OpenAIChatCompletionClient(
            model=azure_model,
            azure_endpoint=azure_endpoint,
            api_key=azure_key,
        )

    # 2. Anthropic Claude
    anthropic_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    anthropic_model = os.getenv("ANTHROPIC_MODEL", "").strip()

    if anthropic_key and anthropic_model:
        print(f"[LLM] Using Anthropic Claude ({anthropic_model})")
        return AnthropicClient(
            api_key=anthropic_key,
            model=anthropic_model,
        )

    # 3. Local fallback (LM Studio)
    fallback_url = os.getenv("FALLBACK_LLM_BASE_URL", "http://localhost:1234/v1").strip()
    fallback_key = os.getenv("FALLBACK_LLM_API_KEY", "lm-studio").strip()
    fallback_model = os.getenv("FALLBACK_LLM_MODEL", "gemma-4-31b-it").strip()

    if not fallback_url:
        raise RuntimeError(
            "No LLM provider configured. Set Azure OpenAI, ANTHROPIC_*, or FALLBACK_LLM_* vars in .env."
        )

    print(f"[LLM] Using local LM Studio ({fallback_model} at {fallback_url})")
    return OpenAIChatCompletionClient(
        model=fallback_model,
        base_url=fallback_url,
        api_key=fallback_key,
    )


def create_classifier_agent(client: OpenAIChatCompletionClient | AnthropicClient) -> Agent:
    instructions = """You are a customer support message classifier. Your ONLY job is to analyze the customer message and output a JSON classification. Do NOT write a customer response.

Analyze the message and output ONLY valid JSON (no markdown fences, no extra text) with these exact fields:

{
  "intent": one of "Refund", "Cancellation", "Question", "Complaint", "Unclear",
  "sentiment": one of "Neutral", "Frustrated", "Angry", "Confused",
  "urgency": one of "Low", "Medium", "High",
  "escalation_triggers": list of strings describing any escalation triggers found (empty list if none). Triggers: customer asks for manager/supervisor, billing dispute over $100, customer contacted 3+ times about same issue, mentions lawyers/GDPR/chargebacks/regulators,
  "missing_info": true if the customer's message lacks key details needed to act (e.g., no account info, no dates, no amounts for a refund request), false otherwise,
  "reasoning": list of 2-4 short strings explaining your classification logic
}

Be precise with intent. If the message is mostly venting with no clear actionable request, use "Complaint". If it could be multiple intents and you cannot determine the primary one, use "Unclear"."""

    return Agent(
        client=client,
        name="ClassifierAgent",
        instructions=instructions,
    )


def create_policy_advisor_agent(
    client: OpenAIChatCompletionClient | AnthropicClient, handbook_text: str
) -> Agent:
    instructions = f"""You are a support policy advisor. You receive a customer message and its classification. Your job is to identify which company policies apply and what actions are allowed.

Output ONLY valid JSON (no markdown fences, no extra text) with these fields:

{{
  "applicable_policies": list of strings describing relevant policies from the handbook,
  "recommended_action": one of "reply", "clarify", "escalate", "refund_ticket", "cancellation_ticket",
  "policy_references": list of short quotes or paraphrases from the handbook that support your recommendation,
  "constraints": list of strings describing what the response must NOT do or promise
}}

CRITICAL RULES:
- ONLY reference policies from the handbook below. Never invent rules.
- If the handbook does not cover a scenario, say so in constraints.
- If escalation triggers are present, recommended_action MUST be "escalate".
- If missing_info is true, recommended_action MUST be "clarify".

=== SUPPORT HANDBOOK ===
{handbook_text}
=== END HANDBOOK ==="""

    return Agent(
        client=client,
        name="PolicyAdvisorAgent",
        instructions=instructions,
    )


def create_responder_agent(client: OpenAIChatCompletionClient | AnthropicClient) -> Agent:
    instructions = """You are a customer support responder. You receive the customer's original message, the classification, the policy advice, and the determined action. Write the customer-facing response.

RULES:
- Acknowledge what the customer said before giving the answer. Especially if they're upset.
- Keep it short and human. Not a corporate chatbot.
- Never invent features, policies, or rules. Only reference what the policy advisor provided.
- Do NOT paste generic templates. Make it specific to what the customer asked.
- If the action is "clarify": politely ask for the specific missing details. Do not guess.
- If the action is "escalate": acknowledge the customer's concern and confirm a senior team member will follow up. Do not try to resolve the issue yourself.
- If the action is "refund_ticket" or "cancellation_ticket": explain what will happen next, referencing the specific policy.
- Do NOT mention internal systems, agent names, or that you are an AI. The customer sees one support team.

Output ONLY the customer-facing response text. No JSON, no labels, no metadata."""

    return Agent(
        client=client,
        name="ResponderAgent",
        instructions=instructions,
    )


def create_reviewer_agent(
    client: OpenAIChatCompletionClient | AnthropicClient, handbook_text: str
) -> Agent:
    instructions = f"""You are a senior support quality reviewer. You receive a draft customer response along with the original message, classification, and policy advice. Your job is to review the draft for accuracy and tone.

Output ONLY valid JSON (no markdown fences, no extra text) with these fields:

{{
  "approved": true or false,
  "issues": list of strings describing any problems found (empty if approved),
  "revised_response": the corrected response text if not approved, or null if approved
}}

CHECK FOR:
1. Policy accuracy: Does the response match the handbook? Are any policies invented or misstated?
2. Tone: Is it human, empathetic, and non-generic? Does it acknowledge the customer first?
3. Completeness: Does it address what the customer actually asked?
4. Forbidden actions: Does it promise something the handbook doesn't allow? Does it share cross-account info? Does it invent features?
5. Action alignment: If the action is "escalate", does the response try to resolve instead? If "clarify", does it guess instead of asking?

If the draft is good, set approved=true and issues=[]. If not, provide the corrected version in revised_response.

=== SUPPORT HANDBOOK ===
{handbook_text}
=== END HANDBOOK ==="""

    return Agent(
        client=client,
        name="ReviewerAgent",
        instructions=instructions,
    )
