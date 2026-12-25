"""Demo screen. Run: python demo.py  then open http://127.0.0.1:8000"""
from dataclasses import asdict
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse
from app import audit
from app.engine import evaluate
from simulate import SCENARIOS, REGISTRY

def page(name):
    events = SCENARIOS[name]
    r = evaluate("PAY-1", events, REGISTRY)
    color = {"HOLD": "#c0392b", "REVIEW": "#b9770e", "ALLOW": "#1e8449"}[r["action"]]
    nav = "".join(f'<a href="/?s={escape(n)}">{escape(n)}</a>' for n in SCENARIOS)
    why = "".join(f"<li><b>{f['rule']}</b> +{f['points']}: {escape(f['reason'])} {f['events']}</li>" for f in r["findings"]) or "<li>No rule triggered</li>"
    line = "".join(f"<tr><td>{e.id}</td><td>{e.ts:%d %b %H:%M}</td><td>{e.type}</td><td>{e.actor} ({e.role})</td></tr>"
                   for e in sorted(events, key=lambda e: e.ts))
    chain = []
    for e in events:
        audit.append(chain, asdict(e))
    anchor = audit.head(chain)
    before = audit.verify(chain, anchor)[1]
    chain[0]["record"]["actor"] = "attacker"
    after = audit.verify(chain, anchor)[1]
    return f"""<!doctype html><meta charset="utf-8"><title>PayWitness demo</title>
<style>body{{font:16px system-ui;max-width:860px;margin:24px auto;padding:0 12px}}
a{{display:inline-block;margin:4px;padding:8px 12px;border:1px solid #888;border-radius:6px;text-decoration:none}}
td{{padding:4px 12px;border-bottom:1px solid #ddd}}h2{{color:{color}}}</style>
<h1>PayWitness</h1><p>Synthetic data only</p>{nav}
<h2>{escape(name)}: {r['action']} (risk {r['score']}/100)</h2><ul>{why}</ul>
<h3>Event timeline</h3><table>{line}</table>
<h3>Audit log</h3><p>Before tampering: {before}<br>After editing entry 0: {after}</p>"""

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        name = parse_qs(urlparse(self.path).query).get("s", [""])[0]
        body = page(name if name in SCENARIOS else next(iter(SCENARIOS))).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
