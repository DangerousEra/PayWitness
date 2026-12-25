"""Creates synthetic demo data through the running API. Needs SEED_PASSWORD."""
import os, httpx
c = httpx.Client(base_url=os.getenv("API_URL", "http://127.0.0.1:8000"))
PW = os.environ["SEED_PASSWORD"]

def auth(name, device="office-laptop", password=PW):
    r = c.post("/login", json={"name": name, "password": password}, headers={"X-Device-Id": device})
    if password == PW:
        r.raise_for_status()
    return {"Authorization": f"Bearer {r.json().get('token')}"}

def payment(vendor, amount):
    response = c.post("/payments", json={"vendor": vendor, "amount": amount}, headers=auth("ravi"))
    response.raise_for_status()
    pid = response.json()["payment"]
    for name in ("anita", "vikram"):
        c.post(f"/payments/{pid}/approve", headers=auth(name)).raise_for_status()

for vendor, account in (("Sharma-Traders", "SIM-1001"), ("Ganga-Supplies", "SIM-2002")):
    c.post(f"/vendors/{vendor}", json={"account": account}, headers=auth("meera")).raise_for_status()
    c.post(f"/vendors/{vendor}/verify", json={"account": account}, headers=auth("vikram")).raise_for_status()

payment("Sharma-Traders", 180000)
for _ in range(3):
    auth("meera", "unknown-device", "wrong-guess")
c.put("/vendors/Ganga-Supplies/account", json={"account": "SIM-9999"},
      headers=auth("meera", "unknown-device")).raise_for_status()
payment("Ganga-Supplies", 250000)
print("Seeded one clean and one attacked payment")
