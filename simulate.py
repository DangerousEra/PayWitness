"""Synthetic scenarios. Run: python simulate.py"""
from dataclasses import asdict
from datetime import datetime, timedelta
from app import audit
from app.engine import Event, evaluate

T = datetime(2026, 12, 1, 9)
ROLES = {"meera": "vendor_manager", "ravi": "clerk", "anita": "approver",
         "vikram": "controller", "sam": "admin"}

def ev(i, hours, type, actor, **data):
    return Event(i, T + timedelta(hours=hours), type, actor, ROLES[actor], "V1", data)

def pay(account, hours=200, approvers=("anita", "vikram")):
    return [ev("P", hours, "payment_created", "ravi", payment="PAY-1", amount=250_000, account=account)] + \
           [ev(f"A{n}", hours + n, "payment_approved", a, payment="PAY-1") for n, a in enumerate(approvers, 1)]

BASE = [ev("V", 0, "vendor_created", "meera", account="ACC-GOOD")]

def change(actor, hours=198):
    return ev("C", hours, "bank_changed", actor, account="ACC-NEW")

SCENARIOS = {
    "1 normal": BASE + pay("ACC-GOOD"),
    "2 unauthorized change": BASE + [change("ravi")] + pay("ACC-NEW"),
    "3 compromised account": BASE
        + [ev(f"F{n}", 196, "failed_login", "meera") for n in range(3)]
        + [ev("L", 197, "login", "meera", new_device=True), change("meera")] + pay("ACC-NEW"),
    "4 approval manipulation": BASE + [ev("R", 199, "approval_rule_changed", "sam", new_required=1)]
        + pay("ACC-GOOD", approvers=("anita",)),
    "5 change then payment": BASE + [change("meera")] + pay("ACC-NEW"),
    "6 direct database edit": [ev("V", 0, "vendor_created", "meera", account="ACC-EVIL")] + pay("ACC-EVIL"),
}
REGISTRY = {"V1": "ACC-GOOD"}

if __name__ == "__main__":
    for name, events in SCENARIOS.items():
        r = evaluate("PAY-1", events, REGISTRY)
        print(f"\n{name}: {r['action']} (score {r['score']})")
        for f in r["findings"]:
            print(f"  +{f['points']} {f['rule']}: {f['reason']} {f['events']}")
    chain = []
    for e in SCENARIOS["5 change then payment"]:
        audit.append(chain, asdict(e))
    anchor = audit.head(chain)
    chain[1]["record"]["data"]["account"] = "ACC-GOOD"
    print("\n7 audit tampering:", audit.verify(chain, anchor))
