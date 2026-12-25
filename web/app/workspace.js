"use client";
import { useState } from "react";

const tone = { HOLD: "text-red-700 border-red-700", REVIEW: "text-amber-700 border-amber-700", ALLOW: "text-emerald-700 border-emerald-700" };
const btn = "border border-slate-800 bg-white px-3 py-1.5";

let fallbackDeviceId;
function deviceId() {
  const key = "paywitness-device-id";
  const generate = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
    byte => byte.toString(16).padStart(2, "0")).join("");
  try {
    let id = localStorage.getItem(key);
    if (!id) {
      id = generate();
      localStorage.setItem(key, id);
    }
    return id;
  } catch {
    fallbackDeviceId ||= generate();
    return fallbackDeviceId;
  }
}

export default function Page() {
  const [token, setToken] = useState("");
  const [role, setRole] = useState("");
  const [operation, setOperation] = useState("");
  const [name, setName] = useState("vikram");
  const [password, setPassword] = useState("");
  const [list, setList] = useState([]);
  const [vendors, setVendors] = useState([]);
  const [audit, setAudit] = useState(null);
  const [sel, setSel] = useState(null);
  const [events, setEvents] = useState([]);
  const [cited, setCited] = useState([]);
  const [msg, setMsg] = useState("");

  async function api(path, options = {}, t = token) {
    const r = await fetch("/api" + path, { ...options,
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${t}`, ...options.headers } });
    const body = await r.json().catch(() => ({}));
    if (r.status === 401 && t) {
      signOut();
      throw new Error("Session expired. Please sign in again.");
    }
    if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail
      : body.detail?.action ? "Payment held. It was not executed." : `Request failed (${r.status})`);
    return body;
  }
  async function open(p, t = token) {
    setSel(p); setCited([]);
    setEvents(await api(`/payments/${p.payment}/timeline`, {}, t));
  }
  async function load(t = token, activeRole = role, preferred = sel?.payment) {
    const [rows, vendorRows, auditStatus] = await Promise.all([
      api("/payments", {}, t),
      api("/vendors", {}, t),
      ["controller", "admin"].includes(activeRole) ? api("/audit/status", {}, t) : Promise.resolve(null)
    ]);
    setList(rows);
    setVendors(vendorRows);
    setAudit(auditStatus);
    const next = rows.find(r => r.payment === preferred) || rows[0];
    if (next) await open(next, t);
    else { setSel(null); setEvents([]); }
  }
  const run = fn => async () => { setMsg(""); try { await fn(); } catch (e) { setMsg(e.message); } };
  const signIn = run(async () => {
    const { token: t, role: r } = await api("/login", { method: "POST", body: JSON.stringify({ name, password }),
      headers: { "X-Device-Id": deviceId() } });
    setToken(t); setRole(r); setOperation(""); setPassword(""); await load(t, r);
  });
  const operations = role === "vendor_manager" ? ["Create vendor", "Change account"]
    : role === "controller" ? ["Verify account"]
    : role === "clerk" ? ["Create vendor", "Create payment"] : role === "admin" ? ["Change approval rule"] : [];
  async function submitOperation(e) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const vendor = String(data.get("vendor")).trim();
    const account = String(data.get("account") || "").trim();
    const path = `/vendors/${encodeURIComponent(vendor)}`;
    const [url, method, body] = operation === "Create vendor" ? [path, "POST", { account }]
      : operation === "Change account" ? [path + "/account", "PUT", { account }]
      : operation === "Verify account" ? [path + "/verify", "POST", { account }]
      : operation === "Change approval rule" ? ["/policy/approval", "POST", { new_required: Number(data.get("required")) }]
      : ["/payments", "POST", { vendor, amount: Number(data.get("amount")) }];
    setMsg("");
    try {
      const response = await api(url, { method, body: JSON.stringify(body) });
      setMsg(`${operation} completed.`);
      await load(token, role, response.payment || sel?.payment);
    } catch (error) { setMsg(error.message); }
  }
  function signOut() {
    setToken(""); setRole(""); setList([]); setSel(null); setEvents([]);
    setCited([]); setMsg(""); setPassword(""); setVendors([]); setAudit(null); setOperation("");
  }
  const act = kind => run(async () => {
    try { await api(`/payments/${sel.payment}/${kind}`, { method: "POST" }); setMsg(`Done: ${kind}`); }
    finally { await load(); }
  });

  if (!token) return (
    <form className="mx-auto mt-24 flex max-w-xs flex-col gap-3 px-4" onSubmit={e => { e.preventDefault(); signIn(); }}>
      <h1 className="text-3xl font-semibold">PayWitness</h1>
      <input className={btn} aria-label="User name" value={name} onChange={e => setName(e.target.value)} />
      <input className={btn} aria-label="Password" type="password" placeholder="Password" value={password} onChange={e => setPassword(e.target.value)} />
      <button className={btn} type="submit">Sign in</button>
      <p role="alert">{msg}</p>
    </form>
  );
  return (
    <main className="mx-auto grid max-w-6xl gap-6 p-4 md:grid-cols-[300px_1fr]">
      <nav>
        <h1 className="mb-3 text-2xl font-semibold">PayWitness</h1>
        <p className="mb-2">{name} · {role.replaceAll("_", " ")}</p>
        <button className={btn} onClick={run(() => load())}>Refresh</button>
        <button className={`${btn} ml-2`} onClick={signOut}>Sign out</button>
        {audit && <p className="mt-3 text-sm text-emerald-800">Audit chain intact · {audit.entries} entries</p>}
        {operations.length > 0 && <div className="my-4 flex flex-col gap-2">
          <label htmlFor="operation">New activity</label>
          <select id="operation" className={btn} value={operation} onChange={e => setOperation(e.target.value)}>
            <option value="">Choose an action</option>
            {operations.map(o => <option key={o}>{o}</option>)}
          </select>
          {operation && <form key={operation} className="flex flex-col gap-2" onSubmit={submitOperation}>
            {operation !== "Change approval rule" && <>
              <input className={btn} name="vendor" list={operation === "Create vendor" ? undefined : "vendor-list"}
                placeholder="Vendor ID" aria-label="Vendor ID" pattern="[A-Za-z0-9][A-Za-z0-9_-]{0,63}" required />
              <datalist id="vendor-list">{vendors.map(v => <option key={v.vendor} value={v.vendor}>{v.verified ? "Verified" : "Unverified"}</option>)}</datalist>
            </>}
            {operation === "Change approval rule"
              ? <input className={btn} name="required" type="number" min="1" max="3" placeholder="Required approvals" aria-label="Required approvals" required />
              : operation === "Create payment"
              ? <input className={btn} name="amount" type="number" min="1" max="1000000000" step="1" placeholder="Amount in rupees" aria-label="Amount in rupees" required />
              : <input className={btn} name="account" minLength="4" maxLength="80" placeholder="Account" aria-label="Account" required />}
            <button className={btn} type="submit">Submit</button>
          </form>}
        </div>}
        <p role="alert" className="my-2">{msg}</p>
        {list.length === 0 && <p className="mt-3">No payments yet.</p>}
        {list.map(p => (
          <button key={p.payment} onClick={run(() => open(p))}
            className={`mt-2 block w-full border-l-4 bg-white p-3 text-left ${tone[p.action]} ${sel?.payment === p.payment ? "ring-2 ring-slate-800" : ""}`}>
            <span className="block text-slate-900">{p.vendor}</span>
            <span className="text-slate-600">₹{p.amount.toLocaleString("en-IN")}</span>
            <b className="float-right">{p.executed ? "Paid" : p.action}</b>
          </button>
        ))}
      </nav>
      {sel && (
        <section className="bg-white p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div><h2 className="text-2xl">{sel.vendor}</h2><p>To account {sel.account}, risk {sel.score} of 100</p>
              <p>{sel.approval_count} of {sel.required_approvals} approvals</p></div>
            <strong className={`-rotate-3 border-4 px-4 py-1 text-3xl ${tone[sel.action]}`}>{sel.action}</strong>
          </div>
          <div className="my-4 flex gap-2">
            {({ clerk: ["execute"], approver: ["approve"], controller: ["approve", "release"] }[role] || []).map(k =>
              <button key={k} className={btn} disabled={sel.executed || (k === "release" && sel.action !== "REVIEW")} onClick={act(k)}>{k[0].toUpperCase() + k.slice(1)} payment</button>)}
          </div>
          <h3 className="font-semibold">Why this decision (select a reason to see its witnesses)</h3>
          {sel.findings.length === 0 && <p>No rule triggered.</p>}
          {sel.findings.map((f, i) => (
            <button key={i} onClick={() => setCited(f.events)} className="block w-full border-b py-2 text-left">{f.reason} <b>+{f.points}</b></button>
          ))}
          <h3 className="mt-5 font-semibold">Timeline</h3>
          <ol>{events.map(e => (
            <li key={e.id} className={`flex flex-wrap gap-x-4 border-l-2 py-1 pl-3 ${cited.includes(e.id) ? "border-red-700 bg-red-50" : "border-slate-300"}`}>
              <time>{new Date(e.ts).toLocaleTimeString()}</time><span>{e.type.replaceAll("_", " ")}</span><span className="text-slate-600">{e.actor}, {e.role}</span>
            </li>))}
          </ol>
        </section>
      )}
    </main>
  );
}
