"""Exercise a disposable Compose project. Requires Docker Compose v2."""
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    if not shutil.which("docker"):
        raise SystemExit("Docker CLI not found. Compose integration tests were not run.")

    project = "pw-test-" + uuid.uuid4().hex[:12]
    env = os.environ.copy()
    values = [secrets.token_hex(24) for _ in range(3)]
    api_port, web_port = free_port(), free_port()
    while web_port == api_port:
        web_port = free_port()
    env.update(DB_PASSWORD=values[0], JWT_SECRET=values[1], SEED_PASSWORD=values[2],
               API_PORT=str(api_port), WEB_PORT=str(web_port))
    compose = ["docker", "compose", "-p", project, "-f", "docker-compose.yml"]

    def command(args):
        print("+", " ".join(args), flush=True)
        p = subprocess.run(args, cwd=ROOT, env=env, text=True, capture_output=True)
        if p.returncode:
            message = p.stderr or p.stdout
            for value in values:
                message = message.replace(value, "[redacted]")
            raise RuntimeError(message.strip() or f"Command failed ({p.returncode})")
        return p.stdout.strip()

    def dc(*args):
        return command([*compose, *args])

    base = f"http://127.0.0.1:{web_port}"

    def request(path, method="GET", data=None, token=None, expected=200):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(base + path, method=method, headers=headers,
                                     data=json.dumps(data).encode() if data is not None else None)
        try:
            response = urllib.request.urlopen(req, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body = json.loads(response.read())
            assert response.status == expected, f"{path}: expected {expected}, got {response.status}: {body}"
            return body

    def wait():
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            try:
                if request("/api/health")["status"] == "ok":
                    return
            except (OSError, ValueError, AssertionError):
                pass
            time.sleep(2)
        raise RuntimeError("Frontend proxy did not become healthy")

    def login(name):
        return request("/api/login", "POST", {"name": name, "password": values[2]})["token"]

    def anchor():
        return json.loads(dc("exec", "-T", "api", "python", "-c",
                             "import json,os; print(json.dumps(json.load(open(os.environ['ANCHOR_FILE']))))"))

    def rows():
        return int(dc("exec", "-T", "db", "psql", "-U", "postgres", "-d", "paywitness",
                      "-tAc", "SELECT count(*) FROM audit"))

    command(["docker", "info"])
    dc("config", "--quiet")
    started = False
    try:
        started = True
        dc("up", "--build", "-d", "--wait", "--wait-timeout", "180")
        wait()
        with urllib.request.urlopen(base, timeout=10) as page:
            assert page.status == 200 and b"PayWitness" in page.read()
        assert rows() == 0, "Expected a fresh PostgreSQL audit table"
        dc("exec", "-T", "web", "node", "-e",
           "fetch('http://api:8000/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))")

        for service in ("api", "web"):
            image = dc("images", "-q", service).splitlines()[0]
            metadata = command(["docker", "image", "inspect", image])
            history = command(["docker", "history", "--no-trunc", "--format", "{{.CreatedBy}}", image])
            assert not any(value in metadata or value in history for value in values), "Secret in image metadata"
            if service == "api":
                check = "import os; assert not any(os.path.exists(p) for p in ['/srv/.env','/srv/anchor.json','/srv/paywitness.db','/data/anchor.json'])"
                command(["docker", "run", "--rm", "--entrypoint", "python", image, "-c", check])
            else:
                check = "const fs=require('fs'); if (['/app/.env','/app/.env.local'].some(p=>fs.existsSync(p))) process.exit(1)"
                command(["docker", "run", "--rm", "--entrypoint", "node", image, "-e", check])

        manager, controller, clerk, approver = (login(n) for n in ("meera", "vikram", "ravi", "anita"))
        request("/api/vendors/V1", "POST", {"account": "GOOD-1001"}, manager)
        request("/api/vendors/V1/verify", "POST", {"account": "GOOD-1001"}, controller)
        clean = request("/api/payments", "POST", {"vendor": "V1", "amount": 100}, clerk)["payment"]
        request(f"/api/payments/{clean}/approve", "POST", token=approver)
        clean_decision = request(f"/api/payments/{clean}/decision", token=clerk)
        assert clean_decision["action"] == "ALLOW"
        request(f"/api/payments/{clean}/execute", "POST", token=clerk)
        request("/api/vendors/V1/account", "PUT", {"account": "BAD-9999"}, manager)
        blocked = request("/api/payments", "POST", {"vendor": "V1", "amount": 100}, clerk)["payment"]
        request(f"/api/payments/{blocked}/approve", "POST", token=approver)
        blocked_decision = request(f"/api/payments/{blocked}/decision", token=clerk)
        assert blocked_decision["action"] == "HOLD"
        request(f"/api/payments/{blocked}/execute", "POST", token=clerk, expected=409)
        status = request("/api/audit/status", token=controller)
        saved_anchor = anchor()
        assert saved_anchor == [status["entries"], status["head"]] and rows() == status["entries"]

        dc("restart")
        wait()
        assert request("/api/audit/status", token=controller) == status
        assert anchor() == saved_anchor and rows() == status["entries"]
        assert request(f"/api/payments/{clean}/decision", token=clerk) == clean_decision
        assert request(f"/api/payments/{blocked}/decision", token=clerk) == blocked_decision
        request(f"/api/payments/{blocked}/execute", "POST", token=clerk, expected=409)
        print("PASS: fresh volumes, service routing, image checks, persistence and blocked execution")
    finally:
        if started:
            dc("down", "--volumes", "--remove-orphans", "--rmi", "local")


if __name__ == "__main__":
    main()
