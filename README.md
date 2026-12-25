# PayWitness

## Local Paperclip setup

Paperclip can coordinate development work for this workspace. Install Node.js 24.11 or newer, then run the following from PowerShell.

```powershell
.\start-paperclip.ps1
```

Open the dashboard URL printed by Paperclip. The launcher uses a local, loopback-only instance and stores its database and secrets in the ignored `.paperclip-data` directory. Keep that directory private. Stop Paperclip with Ctrl+C. The first launch installs the pinned Paperclip package and its dependencies into `.paperclip-tools` and can take several minutes.

Configure a supported agent adapter and provider credentials in Paperclip before enabling agent heartbeats. Use this project directory as the local execution workspace. Agent runs may incur provider charges, so set a budget first.

Synthetic payment monitoring and approval demo. The API records events in a hash-chained audit log and explains each payment decision. No real bank transfers are made.

## Decision workflow

Create a vendor as a vendor manager or clerk, then independently verify its account as a controller. A clerk creates a payment, approvers and controllers approve it, and the clerk executes it when permitted. The dashboard shows the decision, required approvals, and supporting timeline.

The default minimum is one approval, or two for payments of ₹100,000 or more. An admin can increase the requirement for new payments. Attempts to lower the minimum are recorded and can trigger a review. Executed payments retain the decision from execution time.

Controllers can release eligible review decisions independently. Held payments cannot be released. Controllers and admins can inspect audit-chain status in the dashboard or at `GET /audit/status`. The unauthenticated `GET /health` checks the audit chain and returns HTTP 423 if it fails verification.

## Run the standalone demo

```powershell
python simulate.py
python demo.py
```

Open http://127.0.0.1:8000. Stop the demo before starting the API on the same port.

## Run the API and dashboard locally

Python 3.12 and Node.js 20 or newer are recommended. From the project directory in PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:JWT_SECRET = "replace-with-a-random-secret-of-at-least-32-characters"
$env:SEED_PASSWORD = "choose-a-local-demo-password"
.\.venv\Scripts\python.exe -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

In a second PowerShell window, set `SEED_PASSWORD` to the same value and run `.\.venv\Scripts\python.exe seed.py` from the project directory. Seed once per fresh database. In a third window

```powershell
Set-Location web
npm install
npm run dev
```

Open http://localhost:3000. Sign in with the seed password and one of `meera` (vendor manager), `ravi` (clerk), `anita` (approver), `vikram` or `neha` (controller), or `sam` (admin). Sign out to switch roles. API docs are at http://127.0.0.1:8000/docs.

## Docker Compose

Set `DB_PASSWORD`, `JWT_SECRET` and `SEED_PASSWORD` in your shell. Use a URL-safe database password and a JWT secret of at least 32 characters. Then run

```powershell
docker compose up --build -d --wait
```

Open http://localhost:3000. The Scenario Lab works immediately. The API is available at http://127.0.0.1:8000/docs. To populate the workspace, run `python seed.py` with `httpx` installed and the same `SEED_PASSWORD`. Seed once per fresh database.

The frontend is built with `API_URL=http://api:8000` so its server-side rewrites reach the API over the Compose network. `WEB_PORT` and `API_PORT` can override the host ports. If you change the API host in the build arguments, rebuild the frontend.

For a disposable integration test, run

```powershell
python scripts/compose_smoke.py
```

The script requires Docker Compose v2 and a running Docker daemon. It creates a uniquely named test project, checks the frontend proxy, PostgreSQL, image metadata, audit anchor and blocked execution across a restart, then removes that test project's volumes and images. Normal `docker compose down` retains the application's named volumes. Avoid `down --volumes` if you need the data.

## Checks and limits

Run `python -m pytest -q` in the Python environment. Run `npm run build` in `web` after installing dependencies.

The API uses SQLite locally and PostgreSQL in Compose. Keep a single API worker. The audit anchor is a separate file (`ANCHOR_FILE`, default `anchor.json`), which must be protected and backed up independently of the database. A failed anchor update locks the API until the log and anchor are investigated and reconciled. This demo uses shared seed credentials and a browser-provided device ID. Production use needs individual credentials, trusted device authentication, rate limiting, protected external anchoring, and transactional multi-worker storage.
