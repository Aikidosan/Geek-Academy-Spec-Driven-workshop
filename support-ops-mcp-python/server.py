"""SupportOps MCP Server — exposes customer data-access and support action tools.

Run:
    python server.py

Exposes Streamable HTTP endpoint at http://localhost:5058/mcp
"""

import json
import pathlib
from datetime import datetime, timedelta

from mcp.server.fastmcp import FastMCP

# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

_DATA_PATH = pathlib.Path(__file__).parent.parent / "mock-data-lab2" / "mock_customers.json"


def _load_customers() -> list[dict]:
    return json.loads(_DATA_PATH.read_text(encoding="utf-8"))


def _find_customer(email: str) -> dict | None:
    for c in _load_customers():
        if c["customer_email"].lower() == email.strip().lower():
            return c
    return None


# ---------------------------------------------------------------------------
# In-memory ticket store (mock)
# ---------------------------------------------------------------------------

_tickets: list[dict] = []
_next_ticket_id = 1001


def _new_ticket_id() -> int:
    global _next_ticket_id
    tid = _next_ticket_id
    _next_ticket_id += 1
    return tid


# ---------------------------------------------------------------------------
# MCP Server
# ---------------------------------------------------------------------------

mcp = FastMCP(
    name="SupportOps",
    host="127.0.0.1",
    port=5058,
    stateless_http=True,
)


# ---------- Data-access tools ----------


@mcp.tool()
def lookup_customer(email: str) -> str:
    """Look up a customer by email address. Returns customer profile data including plan, account status, signup date, billing history, and recent contact count. Use this to personalize responses and check policy eligibility."""
    customer = _find_customer(email)
    if customer is None:
        return json.dumps({"found": False, "error": f"No customer found with email: {email}"})
    return json.dumps({"found": True, "customer": customer}, indent=2)


@mcp.tool()
def check_refund_eligibility(email: str) -> str:
    """Check whether a customer is eligible for a refund based on company policies and their account history. Returns eligibility status, reasoning, and applicable policy rules."""
    customer = _find_customer(email)
    if customer is None:
        return json.dumps({
            "eligible": False,
            "reason": "Customer not found",
            "policy_notes": [],
        })

    signup = datetime.strptime(customer["signup_date"], "%Y-%m-%d")
    now = datetime.now()
    days_since_signup = (now - signup).days
    refunds_last_year = customer.get("refunds_last_12_months", 0)
    last_charge = customer.get("last_charge_amount", 0)
    status = customer.get("account_status", "unknown")

    policy_notes: list[str] = []
    eligible = False
    reason = ""

    # Rule 1: within first 30 days — always eligible
    if days_since_signup <= 30:
        eligible = True
        reason = "Within first 30 days of signup — refund is straightforward."
        policy_notes.append("First-month refund: automatic approval, no justification needed.")

    # Rule 2: already had a refund in the past year
    elif refunds_last_year >= 1:
        eligible = False
        reason = "Customer already received a goodwill refund within the past 12 months."
        policy_notes.append("One goodwill refund per customer per year (unless billing error).")

    # Rule 3: general eligibility after 30 days
    else:
        eligible = True
        reason = "Customer has no recent refunds and may qualify for a goodwill refund."
        policy_notes.append("Post-30-day refunds allowed on a case-by-case basis for polite first-time requests.")

    # Additional context
    if last_charge > 100:
        policy_notes.append(f"Billing amount ${last_charge:.2f} exceeds $100 — requires escalation review.")

    if status == "past_due":
        policy_notes.append("Account is past due — resolve billing status before processing refund.")

    return json.dumps({
        "eligible": eligible,
        "reason": reason,
        "policy_notes": policy_notes,
        "customer_summary": {
            "name": customer["customer_name"],
            "plan": customer["plan"],
            "days_since_signup": days_since_signup,
            "refunds_last_12_months": refunds_last_year,
            "last_charge_amount": last_charge,
            "account_status": status,
        },
    }, indent=2)


# ---------- Business-action tools ----------


@mcp.tool()
def create_support_ticket(
    customer_email: str,
    subject: str,
    description: str,
    ticket_type: str = "general",
) -> str:
    """Create a support ticket for a customer. ticket_type must be one of: general, escalation, cancellation. Returns the created ticket with its ID."""
    valid_types = ("general", "escalation", "cancellation")
    if ticket_type not in valid_types:
        return json.dumps({"success": False, "error": f"Invalid ticket_type. Must be one of: {valid_types}"})

    customer = _find_customer(customer_email)
    customer_name = customer["customer_name"] if customer else "Unknown"

    ticket = {
        "ticket_id": _new_ticket_id(),
        "customer_email": customer_email,
        "customer_name": customer_name,
        "subject": subject,
        "description": description,
        "ticket_type": ticket_type,
        "status": "open",
        "created_at": datetime.now().isoformat(),
        "tags": ["ESCALATE"] if ticket_type == "escalation" else [],
    }
    _tickets.append(ticket)
    return json.dumps({"success": True, "ticket": ticket}, indent=2)


@mcp.tool()
def request_refund(
    customer_email: str,
    amount: float,
    reason: str,
) -> str:
    """Submit a refund request for a customer. Records the refund and creates an associated ticket. The refund goes back to the original payment method and takes 5-7 business days."""
    customer = _find_customer(customer_email)
    if customer is None:
        return json.dumps({"success": False, "error": f"No customer found with email: {customer_email}"})

    if amount <= 0:
        return json.dumps({"success": False, "error": "Refund amount must be positive."})

    ticket = {
        "ticket_id": _new_ticket_id(),
        "customer_email": customer_email,
        "customer_name": customer["customer_name"],
        "subject": f"Refund request — ${amount:.2f}",
        "description": reason,
        "ticket_type": "refund",
        "status": "open",
        "created_at": datetime.now().isoformat(),
        "tags": ["REFUND"],
        "refund_amount": amount,
    }
    _tickets.append(ticket)

    return json.dumps({
        "success": True,
        "refund": {
            "ticket_id": ticket["ticket_id"],
            "customer_name": customer["customer_name"],
            "amount": amount,
            "status": "pending",
            "estimated_processing": "5-7 business days",
            "payment_method": "original payment method on file",
        },
    }, indent=2)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Starting SupportOps MCP server at http://127.0.0.1:5058/mcp")
    mcp.run(transport="streamable-http")
