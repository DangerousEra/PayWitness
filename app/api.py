"""PayWitness API. The audit table is the event store; payments are simulated."""
import hashlib, hmac, json, os, threading, uuid
from typing import Annotated
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import create_engine, text
from app import audit, scenarios
from app.engine import Event, PERMISSIONS, evaluate

SECRET, PASSWORD = os.environ.get("JWT_SECRET", ""), os.environ.get("SEED_PASSWORD", "")
if len(SECRET) < 32 or not PASSWORD:
    raise RuntimeError("Set JWT_SECRET to at least 32 characters and set SEED_PASSWORD")
ANCHOR = os.getenv("ANCHOR_FILE", "anchor.json")
db = create_engine(os.getenv("DATABASE_URL", "sqlite:///paywitness.db"))
lock = threading.RLock()  # run with a single worker
USERS = {"meera": "vendor_manager", "ravi": "clerk", "anita": "approver",
         "vikram": "controller", "neha": "controller", "sam": "admin"}
MAX_APPROVALS = sum("payment_approved" in PERMISSIONS.get(role, set()) for role in USERS.values())
# These cannot be overridden by a manual release.
NO_RELEASE = {"RBAC", "ACCOUNT_MISMATCH", "REGISTRY_MISMATCH", "SOD", "MISSING_APPROVAL"}

def q(sql, **args):
    with db.begin() as c:
        result = c.execute(text(sql), args)
        return result.fetchall() if result.returns_rows else []

def pw_hash(password, name):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), name.encode(), 200_000).hex()

for ddl in ("audit (seq INTEGER PRIMARY KEY, record TEXT, prev TEXT, hash TEXT)",
            "users (name TEXT PRIMARY KEY, role TEXT, pw TEXT, device TEXT)"):
    q(f"CREATE TABLE IF NOT EXISTS {ddl}")
for n, r in USERS.items():
    if not q("SELECT 1 FROM users WHERE name=:n", n=n):
        q("INSERT INTO users VALUES (:n,:r,:p,NULL)", n=n, r=r, p=pw_hash(PASSWORD, n))

def chain():
    rows = q("SELECT seq, record, prev, hash FROM audit ORDER BY seq")
    if any(seq != i for i, (seq, *_) in enumerate(rows, 1)):
        raise ValueError("Audit sequence is not contiguous")
    return [{"record": json.loads(a), "prev": b, "hash": c} for _, a, b, c in rows]

def trusted_chain():
    with lock:
        return _trusted_chain()

def _trusted_chain():
    try:
        rows = chain()
    except (ValueError, TypeError):
        raise HTTPException(423, "Audit log contains invalid records")
    try:
        with open(ANCHOR, encoding="utf-8") as f:
            anchor = json.load(f)
    except FileNotFoundError:
        anchor = None
    except (ValueError, OSError):
        raise HTTPException(423, "Audit anchor is unreadable")
    if anchor is not None and anchor != list(audit.head(rows)):
        raise HTTPException(423, "Audit log does not match its anchor")
    ok, why = audit.verify(rows, anchor)
    if not ok or (rows and anchor is None):
        raise HTTPException(423, f"Audit log failed verification: {why}")
    return rows

def log(type, user, vendor="", **data):
    with lock:
        return _log(type, user, vendor, **data)

def _log(type, user, vendor="", **data):
    rows = trusted_chain()
    rec = {"id": uuid.uuid4().hex, "ts": datetime.now(timezone.utc).isoformat(),
           "type": type, "actor": user[0], "role": user[1], "vendor": vendor, "data": data}
    audit.append(rows, rec)
    q("INSERT INTO audit VALUES (:s,:r,:p,:h)", s=len(rows), r=json.dumps(rec),
      p=rows[-1]["prev"], h=rows[-1]["hash"])
    with open(ANCHOR + ".tmp", "w", encoding="utf-8") as f:
        json.dump(audit.head(rows), f)
    os.replace(ANCHOR + ".tmp", ANCHOR)
    return rec["id"]

def events():
    return [Event(**{**r["record"], "ts": datetime.fromisoformat(r["record"]["ts"])}) for r in trusted_chain()]

app = FastAPI(title="PayWitness")


@app.get("/demo/scenarios")
def demo_catalog():
    return scenarios.catalog()


@app.post("/demo/scenarios/{scenario_id}/run")
def demo_run(scenario_id: str):
    if scenario_id not in scenarios.SCENARIOS:
        raise HTTPException(404, "Unknown scenario")
    return scenarios.run(scenario_id)

class Login(BaseModel):
    name: str
    password: str

@app.post("/login")
def login(body: Login, x_device_id: str = Header("unknown")):
    with lock:
        row = q("SELECT role, pw, device FROM users WHERE name=:n", n=body.name)
        if not row:
            raise HTTPException(401, "Invalid credentials")
        role, stored, device = row[0]
        if not hmac.compare_digest(stored, pw_hash(body.password, body.name)):
            log("failed_login", (body.name, role))
            raise HTTPException(401, "Invalid credentials")
        log("login", (body.name, role), new_device=bool(device) and device != x_device_id)
        if not device:
            q("UPDATE users SET device=:d WHERE name=:n", d=x_device_id, n=body.name)
    exp = datetime.now(timezone.utc) + timedelta(hours=1)
    return {"token": jwt.encode({"sub": body.name, "exp": exp}, SECRET, algorithm="HS256"), "role": role}

def current(authorization: str = Header("")):
    try:
        if not authorization.startswith("Bearer "):
            raise ValueError()
        name = jwt.decode(authorization[7:], SECRET, algorithms=["HS256"])["sub"]
        role = USERS[name]
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise HTTPException(401, "Invalid token")
    return name, role

def need(user, action):
    if action not in PERMISSIONS.get(user[1], set()):
        with lock:
            log("denied", user, action=action)
        raise HTTPException(403, f"{user[1]} cannot perform {action}")

class Account(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    account: str = Field(min_length=4, max_length=80)

VendorId = Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]

class ApprovalRule(BaseModel):
    new_required: int = Field(ge=1, le=MAX_APPROVALS)

@app.post("/policy/approval")
def change_approval_rule(body: ApprovalRule, user=Depends(current)):
    need(user, "approval_rule_changed")
    with lock:
        return {"event": log("approval_rule_changed", user, new_required=body.new_required),
                "policy_minimum_unchanged": True}

@app.post("/vendors/{vendor}")
def create_vendor(vendor: VendorId, body: Account, user=Depends(current)):
    need(user, "vendor_created")
    with lock:
        if any(e.type == "vendor_created" and e.vendor == vendor for e in events()):
            raise HTTPException(409, "Vendor exists")
        return {"event": log("vendor_created", user, vendor, account=body.account)}

@app.put("/vendors/{vendor}/account")
def change_account(vendor: VendorId, body: Account, user=Depends(current)):
    need(user, "bank_changed")
    with lock:
        if not any(e.type == "vendor_created" and e.vendor == vendor for e in events()):
            raise HTTPException(404, "Unknown vendor")
        return {"event": log("bank_changed", user, vendor, account=body.account)}

@app.post("/vendors/{vendor}/verify")
def verify_account(vendor: VendorId, body: Account, user=Depends(current)):
    """Controller types the account confirmed with the vendor through a separate channel."""
    need(user, "bank_change_verified")
    with lock:
        history = [e for e in events() if e.vendor == vendor and e.type in ("vendor_created", "bank_changed")]
        if not history or history[-1].data["account"] != body.account:
            raise HTTPException(409, "Account does not match the vendor record")
        if history[-1].actor == user[0]:
            raise HTTPException(403, "You cannot verify your own change")
        log("bank_change_verified", user, vendor, change=history[-1].id)
    return {"verified": True}

class Payment(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    vendor: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    amount: int = Field(gt=0, le=1_000_000_000)

@app.post("/payments")
def create_payment(body: Payment, user=Depends(current)):
    need(user, "payment_created")
    with lock:
        history = [e for e in events() if e.vendor == body.vendor and e.type in ("vendor_created", "bank_changed")]
        if not history:
            raise HTTPException(404, "Unknown vendor")
        pid = uuid.uuid4().hex
        log("payment_created", user, body.vendor, payment=pid, amount=body.amount,
            account=history[-1].data["account"])
    return {"payment": pid}

def find(pid):
    all_events = events()
    mine = [e for e in all_events if e.data.get("payment") == pid]
    if not mine:
        raise HTTPException(404, "Unknown payment")
    return all_events, mine

def decide(pid, all_events=None):
    if all_events is None:
        all_events, _ = find(pid)
    # Preserve the decision at execution time when later vendor or policy
    # changes occur. Pending payments continue to use the current evidence.
    for index, event in enumerate(all_events):
        if event.type == "payment_executed" and event.data.get("payment") == pid:
            if "decision" in event.data:
                return event.data["decision"]
            all_events = all_events[:index + 1]
            break
    changes, registry = {}, {}
    for e in all_events:
        if e.type in ("vendor_created", "bank_changed"):
            changes[e.id] = e
        elif e.type == "bank_change_verified":
            change = changes.get(e.data.get("change"))
            if change and change.vendor == e.vendor and e.role == "controller" and e.actor != change.actor:
                registry[e.vendor] = change.data["account"]
    return evaluate(pid, all_events, registry)

@app.post("/payments/{pid}/approve")
def approve(pid: str, user=Depends(current)):
    need(user, "payment_approved")
    with lock:
        mine = find(pid)[1]
        if any(e.type == "payment_executed" or (e.type == "payment_approved" and e.actor == user[0]) for e in mine):
            raise HTTPException(409, "Payment already executed or approved by you")
        vendor = mine[0].vendor
        log("payment_approved", user, vendor, payment=pid)
    return {"approved": True}

@app.get("/payments/{pid}/decision")
def decision(pid: str, user=Depends(current)):
    return decide(pid)

@app.post("/payments/{pid}/release")
def release(pid: str, user=Depends(current)):
    need(user, "payment_released")
    with lock:
        result = decide(pid)
        all_events, mine = find(pid)
        if any(e.type == "payment_executed" for e in mine):
            raise HTTPException(409, "Already executed")
        if any(e.type == "payment_released" and e.data.get("findings") == result["findings"] for e in mine):
            raise HTTPException(409, "This decision was already released")
        involved = {e.actor for e in mine} | {e.actor for e in all_events
                    if e.type == "bank_changed" and e.vendor == mine[0].vendor}
        changes = {e.id for e in all_events if e.type == "bank_changed" and e.vendor == mine[0].vendor}
        involved.update(e.actor for e in all_events if e.type == "bank_change_verified"
                        and e.vendor == mine[0].vendor and e.data.get("change") in changes)
        rules = {f["rule"] for f in result["findings"]}
        if result["action"] != "REVIEW" or user[0] in involved or rules & NO_RELEASE:
            raise HTTPException(403, "Release not allowed")
        log("payment_released", user, mine[0].vendor, payment=pid, findings=result["findings"])
    return {"released": True}

@app.post("/payments/{pid}/execute")
def execute(pid: str, user=Depends(current)):
    need(user, "payment_created")
    with lock:
        result = decide(pid)
        mine = find(pid)[1]
        if user[0] != mine[0].actor:
            raise HTTPException(403, "Only the payment creator can execute it")
        if any(e.type == "payment_executed" for e in mine):
            raise HTTPException(409, "Already executed")
        rules = {f["rule"] for f in result["findings"]}
        released = result["action"] == "REVIEW" and any(
            e.type == "payment_released" and e.data.get("findings") == result["findings"] for e in mine)
        if result["action"] != "ALLOW" and not released:
            log("payment_blocked", user, mine[0].vendor, payment=pid, rules=sorted(rules))
            raise HTTPException(409, result)
        log("payment_executed", user, mine[0].vendor, payment=pid, decision=result)
    return {"executed": True, "simulated": True}

@app.get("/payments")
def payments(user=Depends(current)):
    all_events = events()
    out = []
    for e in (x for x in all_events if x.type == "payment_created"):
        pid = e.data["payment"]
        done = any(x.type == "payment_executed" and x.data["payment"] == pid for x in all_events)
        out.append({**e.data, "vendor": e.vendor, "executed": done, **decide(pid, all_events)})
    return out[::-1]

@app.get("/health")
def health():
    trusted_chain()
    return {"status": "ok", "mode": "synthetic"}

@app.get("/audit/status")
def audit_status(user=Depends(current)):
    if user[1] not in ("controller", "admin"):
        raise HTTPException(403, "Audit status requires a controller or admin")
    rows = trusted_chain()
    return {"status": "intact", "entries": len(rows), "head": audit.head(rows)[1]}

@app.get("/vendors")
def vendors(user=Depends(current)):
    history = events()
    result, changes = {}, {}
    for event in history:
        if event.type in ("vendor_created", "bank_changed"):
            result[event.vendor] = {"vendor": event.vendor, "verified": False}
            changes[event.vendor] = event
        elif event.type == "bank_change_verified" and event.vendor in changes:
            change = changes[event.vendor]
            if (event.role == "controller" and event.actor != change.actor
                    and event.data.get("change") == change.id):
                result[event.vendor]["verified"] = True
    return list(result.values())

@app.get("/payments/{pid}/timeline")
def timeline(pid: str, user=Depends(current)):
    all_events, mine = find(pid)
    for index, event in enumerate(all_events):
        if event.type == "payment_executed" and event.data.get("payment") == pid:
            all_events = all_events[:index + 1]
            break
    cited = {i for f in decide(pid, all_events)["findings"] for i in f["events"]}
    return [{"id": e.id, "ts": e.ts, "type": e.type, "actor": e.actor, "role": e.role}
            for e in all_events
            if e.id in cited or e.data.get("payment") == pid or e.vendor == mine[0].vendor]
