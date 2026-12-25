import pytest
from app import audit
from app.engine import evaluate
from simulate import SCENARIOS, REGISTRY, BASE, change, pay, ev

@pytest.mark.parametrize("name,action", [(n, "ALLOW" if n.startswith("1") else "HOLD") for n in SCENARIOS])
def test_scenarios(name, action):
    assert evaluate("PAY-1", SCENARIOS[name], REGISTRY)["action"] == action

def test_waiting_does_not_clear_unverified_change():
    assert evaluate("PAY-1", BASE + [change("meera", 1)] + pay("ACC-NEW", 900))["action"] == "HOLD"

def test_verified_change_is_allowed():
    ok = ev("K", 2, "bank_change_verified", "vikram", change="C")
    events = BASE + [change("meera", 1), ok] + pay("ACC-NEW", 900)
    assert evaluate("PAY-1", events)["action"] == "ALLOW"

@pytest.mark.parametrize("tamper", [lambda c: c[0]["record"].update(x=9), lambda c: c.pop()])
def test_audit_detects_tampering(tamper):
    chain = []
    audit.append(chain, {"x": 1}); audit.append(chain, {"x": 2})
    anchor = audit.head(chain)
    tamper(chain)
    assert not audit.verify(chain, anchor)[0]
