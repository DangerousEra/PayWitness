"""Deterministic correlation rules. No ML; every point is traceable to event ids."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta

PERMISSIONS = {
    "clerk": {"vendor_created", "payment_created"},
    "vendor_manager": {"vendor_created", "bank_changed"},
    "approver": {"payment_approved"},
    "controller": {"payment_approved", "bank_change_verified", "payment_released"},
    "admin": {"approval_rule_changed"},
}
# Policy lives in code, so an attacker editing the workflow rule cannot lower it.
HIGH_VALUE, HIGH_APPROVALS = 100_000, 2
HOLD_AT, REVIEW_AT = 60, 30

@dataclass(frozen=True)
class Event:
    id: str
    ts: datetime
    type: str
    actor: str
    role: str
    vendor: str = ""
    data: dict = field(default_factory=dict)

def evaluate(payment_id: str, events: list[Event], registry: dict | None = None) -> dict:
    events = sorted(events, key=lambda e: e.ts)
    pay = next(e for e in events if e.type == "payment_created" and e.data["payment"] == payment_id)
    vendor = [e for e in events if e.vendor == pay.vendor]
    approvals = [e for e in events if e.type == "payment_approved" and e.data["payment"] == payment_id]
    accounts = [e for e in vendor if e.type in ("vendor_created", "bank_changed")]
    changes = [e for e in accounts if e.type == "bank_changed"]
    findings = []

    def flag(rule, points, reason, *evidence):
        findings.append({"rule": rule, "points": points, "reason": reason,
                         "events": [e.id for e in evidence]})

    for e in [*accounts, pay, *approvals, *(x for x in vendor if x.type == "bank_change_verified"),
              *(x for x in events if x.type == "approval_rule_changed")]:
        allowed = PERMISSIONS.get(e.role, set())
        if any(e.type in p for p in PERMISSIONS.values()) and e.type not in allowed:
            flag("RBAC", 80, f"{e.actor} ({e.role}) is not permitted to perform {e.type}", e)

    if changes:  # unverified changes never expire, so waiting does not help an attacker
        ch = changes[-1]
        verified = any(v.type == "bank_change_verified" and v.data["change"] == ch.id
                       and v.role == "controller" and v.actor != ch.actor and v.ts >= ch.ts
                       for v in vendor)
        if not verified:
            flag("UNVERIFIED_BANK_CHANGE", 60, "Latest bank change has no independent verification", ch, pay)
        if abs(pay.ts - ch.ts) <= timedelta(hours=72):
            flag("CHANGE_THEN_PAY", 10, "Bank change within 72h of the payment", ch, pay)
        logins = [e for e in events if e.actor == ch.actor and e.type in ("login", "failed_login")
                  and timedelta(0) <= ch.ts - e.ts <= timedelta(hours=24)]
        new_device = [e for e in logins if e.type == "login" and e.data.get("new_device")]
        if new_device:
            failed = [e for e in logins if e.type == "failed_login"]
            flag("SUSPECT_ACCOUNT", 40 if len(failed) >= 3 else 20,
                 f"{ch.actor} used a new device ({len(failed)} failed logins) before changing bank details",
                 *failed, *new_device, ch)

    if accounts and pay.data["account"] != accounts[-1].data["account"]:
        flag("ACCOUNT_MISMATCH", 80, "Payment account differs from vendor record", accounts[-1], pay)

    # Registry is stored apart from vendor records and lists independently verified accounts.
    if registry is not None and pay.data["account"] != registry.get(pay.vendor):
        flag("REGISTRY_MISMATCH", 80, "Payment account is not the verified account on record", pay)

    duties = [*changes[-1:], pay, *approvals]
    for actor in sorted({e.actor for e in duties}):
        mine = [e for e in duties if e.actor == actor]
        if len({e.type for e in mine}) > 1:
            flag("SOD", 60, f"{actor} performed conflicting duties", *mine)

    minimum = HIGH_APPROVALS if pay.data["amount"] >= HIGH_VALUE else 1
    policies = [e for e in events if e.type == "approval_rule_changed" and e.ts <= pay.ts
                and "approval_rule_changed" in PERMISSIONS.get(e.role, set())]
    required = max(minimum, policies[-1].data["new_required"] if policies else minimum)
    valid = {e.actor for e in approvals
             if "payment_approved" in PERMISSIONS.get(e.role, set()) and e.actor != pay.actor}
    if len(valid) < required:
        flag("MISSING_APPROVAL", 60, f"{len(valid)} of {required} required approvals", pay, *approvals)

    for r in (e for e in events if e.type == "approval_rule_changed"):
        if r.data["new_required"] < HIGH_APPROVALS and abs(pay.ts - r.ts) <= timedelta(hours=72):
            flag("RULE_WEAKENED", 30, "Approval rule was weakened near this payment", r, pay)

    score = min(100, sum(f["points"] for f in findings))
    action = "HOLD" if score >= HOLD_AT else "REVIEW" if score >= REVIEW_AT else "ALLOW"
    return {"payment": payment_id, "score": score, "action": action, "findings": findings,
            "required_approvals": required, "approval_count": len(valid)}
