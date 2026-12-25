import os, tempfile
import pytest
d = tempfile.mkdtemp()
os.environ.update(JWT_SECRET="test-secret-test-secret-test-secret", SEED_PASSWORD="pw",
                  DATABASE_URL=f"sqlite:///{d}/t.db", ANCHOR_FILE=f"{d}/a.json")
from fastapi.testclient import TestClient
from app import api

c = TestClient(api.app)

def test_scenario_lab_is_read_only_and_explains_decisions():
    before = api.chain()
    catalog = c.get("/demo/scenarios")
    assert catalog.status_code == 200
    expected = {"bank-change": "HOLD", "policy-change": "REVIEW", "routine": "ALLOW"}
    assert {item["id"] for item in catalog.json()} == set(expected)
    for scenario, action in expected.items():
        response = c.post(f"/demo/scenarios/{scenario}/run")
        assert response.status_code == 200
        result = response.json()
        assert result["decision"]["action"] == action
        assert result["simulated"] is True
        assert result["audit"]["intact"] and result["audit"]["tamper_detected"]
        ids = {event["id"] for event in result["timeline"]}
        assert all(set(f["events"]) <= ids for f in result["decision"]["findings"])
        assert c.post(f"/demo/scenarios/{scenario}/run").json() == result
    assert c.post("/demo/scenarios/unknown/run").status_code == 404
    assert api.chain() == before

@pytest.fixture(autouse=True)
def reset_state(monkeypatch):
    import uuid
    monkeypatch.setattr(api, "ANCHOR", f"{d}/{uuid.uuid4().hex}.json")
    api.q("DELETE FROM audit")
    api.q("UPDATE users SET device=NULL")

def auth(name):
    token = c.post("/login", json={"name": name, "password": "pw"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}

def pay():
    pid = c.post("/payments", json={"vendor": "V1", "amount": 250000}, headers=auth("ravi")).json()["payment"]
    for n in ("anita", "vikram"):
        c.post(f"/payments/{pid}/approve", headers=auth(n))
    return c.post(f"/payments/{pid}/execute", headers=auth("ravi"))

def test_flow():
    assert c.post("/vendors/V1", json={"account": "GOOD1"}, headers=auth("meera")).status_code == 200
    assert c.post("/vendors/V1/verify", json={"account": "GOOD1"}, headers=auth("vikram")).status_code == 200
    assert pay().status_code == 200
    assert c.put("/vendors/V1/account", json={"account": "EVIL1"}, headers=auth("ravi")).status_code == 403
    c.put("/vendors/V1/account", json={"account": "EVIL1"}, headers=auth("meera"))
    assert pay().status_code == 409
    api.q("UPDATE audit SET record = replace(record, 'EVIL1', 'GOOD1')")
    assert c.post("/payments/x/execute", headers={}).status_code == 401
    assert c.post("/login", json={"name": "ravi", "password": "pw"}).status_code == 423

def test_hold_cannot_be_released():
    assert c.put("/vendors/missing/account", json={"account": "EVIL1"}, headers=auth("meera")).status_code == 404
    c.post("/vendors/V1", json={"account": "GOOD1"}, headers=auth("meera"))
    c.post("/vendors/V1/verify", json={"account": "GOOD1"}, headers=auth("vikram"))
    c.put("/vendors/V1/account", json={"account": "EVIL1"}, headers=auth("meera"))
    pid = c.post("/payments", json={"vendor": "V1", "amount": 250000}, headers=auth("ravi")).json()["payment"]
    for name in ("anita", "vikram"):
        c.post(f"/payments/{pid}/approve", headers=auth(name))
    assert c.post(f"/payments/{pid}/release", headers=auth("neha")).status_code == 403
    assert c.post(f"/payments/{pid}/execute", headers=auth("ravi")).status_code == 409

def test_audit_rejects_unanchored_extension():
    auth("ravi")
    rows = api.chain()
    audit = __import__("app.audit", fromlist=["append"])
    audit.append(rows, {"forged": True})
    import json
    last = rows[-1]
    api.q("INSERT INTO audit VALUES (:s,:r,:p,:h)", s=len(rows), r=json.dumps(last["record"]), p=last["prev"], h=last["hash"])
    assert c.post("/login", json={"name": "ravi", "password": "pw"}).status_code == 423

def test_executed_decision_remains_historical():
    assert c.post("/vendors/V1", json={"account": "GOOD1"}, headers=auth("meera")).status_code == 200
    assert c.post("/vendors/V1/verify", json={"account": "GOOD1"}, headers=auth("vikram")).status_code == 200
    clerk = auth("ravi")
    pid = c.post("/payments", json={"vendor": "V1", "amount": 100}, headers=clerk).json()["payment"]
    assert c.post(f"/payments/{pid}/approve", headers=auth("anita")).status_code == 200
    assert c.post(f"/payments/{pid}/execute", headers=clerk).status_code == 200
    assert c.put("/vendors/V1/account", json={"account": "NEW123"}, headers=auth("meera")).status_code == 200
    result = c.get(f"/payments/{pid}/decision", headers=clerk).json()
    assert result["action"] == "ALLOW"
    assert result["approval_count"] == result["required_approvals"] == 1
    timeline = c.get(f"/payments/{pid}/timeline", headers=clerk).json()
    assert timeline[-1]["type"] == "payment_executed"
    assert not any(e["type"] == "bank_changed" for e in timeline)
    vendors = c.get("/vendors", headers=clerk).json()
    assert vendors == [{"vendor": "V1", "verified": False}]

def test_clerk_can_create_but_not_change_vendor():
    clerk = auth("ravi")
    assert c.post("/vendors/CLERK-VENDOR", json={"account": "GOOD1"}, headers=clerk).status_code == 200
    assert c.put("/vendors/CLERK-VENDOR/account", json={"account": "OTHER1"}, headers=clerk).status_code == 403

def test_executed_review_keeps_score_and_reasons_after_later_events(monkeypatch):
    manager, controller, clerk = auth("meera"), auth("vikram"), auth("ravi")
    assert c.post("/vendors/V1", json={"account": "GOOD1"}, headers=manager).status_code == 200
    assert c.post("/vendors/V1/verify", json={"account": "GOOD1"}, headers=controller).status_code == 200
    assert c.post("/policy/approval", json={"new_required": 1}, headers=auth("sam")).status_code == 200
    pid = c.post("/payments", json={"vendor": "V1", "amount": 100}, headers=clerk).json()["payment"]
    assert c.post(f"/payments/{pid}/approve", headers=auth("anita")).status_code == 200
    before = c.get(f"/payments/{pid}/decision", headers=clerk).json()
    assert before["action"] == "REVIEW" and before["score"] == 30
    assert before["findings"][0]["rule"] == "RULE_WEAKENED"
    assert c.post(f"/payments/{pid}/release", headers=auth("neha")).status_code == 200
    assert c.post(f"/payments/{pid}/execute", headers=clerk).status_code == 200
    assert c.put("/vendors/V1/account", json={"account": "NEW123"}, headers=manager).status_code == 200
    assert c.post("/vendors/V1/verify", json={"account": "NEW123"}, headers=controller).status_code == 200
    assert c.post("/policy/approval", json={"new_required": 3}, headers=auth("sam")).status_code == 200
    assert c.get(f"/payments/{pid}/decision", headers=clerk).json() == before
    assert next(p for p in c.get("/payments", headers=clerk).json() if p["payment"] == pid)["findings"] == before["findings"]
    executed = next(e for e in api.events() if e.type == "payment_executed")
    assert executed.data["decision"] == before
    monkeypatch.setattr(api, "evaluate", lambda *args: pytest.fail("Executed decisions must use the snapshot"))
    assert c.get(f"/payments/{pid}/decision", headers=clerk).json() == before

def test_stronger_approval_policy_applies_to_new_payments():
    admin = auth("sam")
    assert c.post("/policy/approval", json={"new_required": 4}, headers=admin).status_code == 422
    assert c.post("/policy/approval", json={"new_required": 3}, headers=admin).status_code == 200
    assert c.post("/vendors/V1", json={"account": "GOOD1"}, headers=auth("meera")).status_code == 200
    assert c.post("/vendors/V1/verify", json={"account": "GOOD1"}, headers=auth("vikram")).status_code == 200
    clerk = auth("ravi")
    pid = c.post("/payments", json={"vendor": "V1", "amount": 100}, headers=clerk).json()["payment"]
    assert c.post(f"/payments/{pid}/approve", headers=auth("anita")).status_code == 200
    result = c.get(f"/payments/{pid}/decision", headers=clerk).json()
    assert result["required_approvals"] == 3
    assert result["action"] == "HOLD"
    assert c.post(f"/payments/{pid}/execute", headers=clerk).status_code == 409

def test_audit_sequence_and_status_permissions():
    controller = auth("vikram")
    clerk = auth("ravi")
    assert c.get("/audit/status", headers=controller).json()["status"] == "intact"
    assert c.get("/audit/status", headers=clerk).status_code == 403
    api.q("UPDATE audit SET seq=seq+100")
    assert c.get("/health").status_code == 423
    assert c.get("/audit/status", headers=controller).status_code == 423

def test_input_validation():
    manager = auth("meera")
    assert c.post("/vendors/bad%20id", json={"account": "GOOD1"}, headers=manager).status_code == 422
    assert c.post("/vendors/V1", json={"account": "   "}, headers=manager).status_code == 422
    assert c.post("/payments", json={"vendor": "V1", "amount": 1_000_000_001}, headers=auth("ravi")).status_code == 422

def test_review_requires_independent_release():
    assert c.post("/vendors/V1", json={"account": "GOOD1"}, headers=auth("meera")).status_code == 200
    controller = auth("vikram")
    assert c.post("/vendors/V1/verify", json={"account": "GOOD1"}, headers=controller).status_code == 200
    assert c.post("/policy/approval", json={"new_required": 1}, headers=auth("sam")).status_code == 200
    clerk = auth("ravi")
    pid = c.post("/payments", json={"vendor": "V1", "amount": 200000}, headers=clerk).json()["payment"]
    assert c.post(f"/payments/{pid}/approve", headers=auth("anita")).status_code == 200
    assert c.post(f"/payments/{pid}/approve", headers=controller).status_code == 200
    assert c.get(f"/payments/{pid}/decision", headers=clerk).json()["action"] == "REVIEW"
    assert c.post(f"/payments/{pid}/release", headers=controller).status_code == 403
    independent = auth("neha")
    assert c.post(f"/payments/{pid}/release", headers=independent).status_code == 200
    assert c.post(f"/payments/{pid}/release", headers=independent).status_code == 409
    assert c.post(f"/payments/{pid}/execute", headers=clerk).status_code == 200
    assert c.post(f"/payments/{pid}/execute", headers=clerk).status_code == 409

def test_bank_change_verifier_cannot_release_review():
    manager, controller = auth("meera"), auth("vikram")
    assert c.post("/vendors/V1", json={"account": "GOOD1"}, headers=manager).status_code == 200
    assert c.put("/vendors/V1/account", json={"account": "NEW123"}, headers=manager).status_code == 200
    assert c.post("/vendors/V1/verify", json={"account": "NEW123"}, headers=controller).status_code == 200
    assert c.post("/policy/approval", json={"new_required": 1}, headers=auth("sam")).status_code == 200
    clerk = auth("ravi")
    pid = c.post("/payments", json={"vendor": "V1", "amount": 100}, headers=clerk).json()["payment"]
    assert c.post(f"/payments/{pid}/approve", headers=auth("anita")).status_code == 200
    assert c.get(f"/payments/{pid}/decision", headers=clerk).json()["action"] == "REVIEW"
    assert c.post(f"/payments/{pid}/release", headers=controller).status_code == 403
    assert c.post(f"/payments/{pid}/release", headers=auth("neha")).status_code == 200
    assert c.post(f"/payments/{pid}/execute", headers=clerk).status_code == 200
