"""Quick smoke test for the MCP server."""
import json
import urllib.request


def call_mcp(method, params=None, rid=1):
    body = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params:
        body["params"] = params
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:5058/mcp",
        data=data,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
    )
    raw = urllib.request.urlopen(req).read().decode()
    for line in raw.split("\n"):
        if line.startswith("data:"):
            return json.loads(line[5:])
    return {}


# 1. List tools
resp = call_mcp("tools/list")
tools = resp.get("result", {}).get("tools", [])
print("=== MCP Tools ===")
for t in tools:
    print(f"  {t['name']}: {t['description'][:80]}")

# 2. lookup_customer
print("\n=== lookup_customer (alice@example.com) ===")
resp = call_mcp("tools/call", {"name": "lookup_customer", "arguments": {"email": "alice@example.com"}}, 2)
text = resp.get("result", {}).get("content", [{}])[0].get("text", "")
print(json.dumps(json.loads(text), indent=2))

# 3. check_refund_eligibility
print("\n=== check_refund_eligibility (rachel.b@example.com) ===")
resp = call_mcp("tools/call", {"name": "check_refund_eligibility", "arguments": {"email": "rachel.b@example.com"}}, 3)
text = resp.get("result", {}).get("content", [{}])[0].get("text", "")
print(json.dumps(json.loads(text), indent=2))

# 4. create_support_ticket
print("\n=== create_support_ticket ===")
resp = call_mcp("tools/call", {"name": "create_support_ticket", "arguments": {
    "customer_email": "alice@example.com",
    "subject": "Test ticket",
    "description": "Smoke test from test_mcp.py",
    "ticket_type": "general",
}}, 4)
text = resp.get("result", {}).get("content", [{}])[0].get("text", "")
print(json.dumps(json.loads(text), indent=2))

# 5. request_refund
print("\n=== request_refund ===")
resp = call_mcp("tools/call", {"name": "request_refund", "arguments": {
    "customer_email": "alice@example.com",
    "amount": 49.99,
    "reason": "Smoke test refund",
}}, 5)
text = resp.get("result", {}).get("content", [{}])[0].get("text", "")
print(json.dumps(json.loads(text), indent=2))
