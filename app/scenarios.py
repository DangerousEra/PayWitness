"""Read-only, synthetic scenarios evaluated by the same rules as the workspace."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

from app import audit
from app.engine import Event, evaluate

SCENARIOS = {
    "bank-change": {
        "title": "Bank account takeover", "category": "Account change",
        "description": "A vendor’s bank details change after a suspicious sign-in.",
        "vendor": "Meridian Components", "amount": 245000,
        "expected": "HOLD", "account": "SIM-8842",
        "explanation": "The payment points to an unverified account after a suspicious sign-in. Independent approvals cannot make the new account trusted.",
    },
    "policy-change": {
        "title": "Approval policy change", "category": "Policy change",
        "description": "An administrator lowers the approval rule shortly before a payment.",
        "vendor": "Atlas Office Supply", "amount": 42000,
        "expected": "REVIEW", "account": "SIM-1001",
        "explanation": "The payment meets its minimum approval requirement, but a recent policy reduction warrants an independent review.",
    },
    "routine": {
        "title": "Routine payment", "category": "Normal activity",
        "description": "A verified vendor receives a payment with independent approvals.",
        "vendor": "Meridian Components", "amount": 245000,
        "expected": "ALLOW", "account": "SIM-1001",
        "explanation": "The account matches the independently verified record and the required approvals are present. No risk rule was triggered.",
    },
}


def catalog():
    return [{"id": key, **value} for key, value in SCENARIOS.items()]


def run(scenario_id):
    scenario = SCENARIOS[scenario_id]
    start = datetime(2026, 1, 15, 9, 0, tzinfo=timezone.utc)
    events = []

    def add(key, minute, kind, actor, role, **data):
        events.append(Event(f"{scenario_id}-{key}", start + timedelta(minutes=minute),
                            kind, actor, role, "V1", data))

    add("vendor", 0, "vendor_created", "Meera", "vendor_manager", account="SIM-1001")
    add("verify", 1, "bank_change_verified", "Vikram", "controller", change=f"{scenario_id}-vendor")
    if scenario_id == "bank-change":
        for i in range(3):
            add(f"failed-{i}", 10 + i, "failed_login", "Meera", "vendor_manager")
        add("login", 13, "login", "Meera", "vendor_manager", new_device=True)
        add("change", 15, "bank_changed", "Meera", "vendor_manager", account=scenario["account"])
    if scenario_id == "policy-change":
        add("policy", 15, "approval_rule_changed", "Sam", "admin", new_required=1)
    payment = f"SIM-{scenario_id.upper()}"
    add("payment", 20, "payment_created", "Ravi", "clerk", payment=payment,
        amount=scenario["amount"], account=scenario["account"])
    add("approval-1", 22, "payment_approved", "Anita", "approver", payment=payment)
    if scenario["amount"] >= 100000:
        add("approval-2", 24, "payment_approved", "Vikram", "controller", payment=payment)

    decision = evaluate(payment, events, {"V1": "SIM-1001"})
    chain = []
    timeline = []
    for event in events:
        record = {"id": event.id, "ts": event.ts.isoformat(), "type": event.type,
                  "actor": event.actor, "role": event.role, "vendor": event.vendor, "data": event.data}
        audit.append(chain, record)
        timeline.append(record)
    anchor = audit.head(chain)
    intact, _ = audit.verify(chain, anchor)
    altered = deepcopy(chain)
    altered[-1]["record"]["actor"] = "Altered actor"
    altered_ok, _ = audit.verify(altered, anchor)
    return {"scenario": {"id": scenario_id, **scenario}, "decision": decision,
            "timeline": timeline, "audit": {"entries": len(chain), "intact": intact,
            "tamper_detected": not altered_ok, "head": anchor[1]}, "simulated": True}
