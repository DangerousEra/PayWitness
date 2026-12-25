"use client";
import { useEffect, useState } from "react";
import { Icon } from "./ui";

const labels = {
  vendor_created: "Vendor created", bank_change_verified: "Account verified",
  failed_login: "Sign-in failed", login: "New device signed in", bank_changed: "Bank details changed",
  approval_rule_changed: "Approval rule changed", payment_created: "Payment created",
  payment_approved: "Payment approved",
};
const ruleNames = {
  UNVERIFIED_BANK_CHANGE: "Unverified bank change", CHANGE_THEN_PAY: "Change followed by payment",
  SUSPECT_ACCOUNT: "Suspicious sign-in", REGISTRY_MISMATCH: "Verified account mismatch",
  RULE_WEAKENED: "Approval rule weakened", MISSING_APPROVAL: "Missing approvals",
  ACCOUNT_MISMATCH: "Account mismatch", RBAC: "Permission violation", SOD: "Conflicting duties",
};
const money = value => "₹" + value.toLocaleString("en-IN");
const time = value => new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" }).format(new Date(value));

export default function ScenarioLab() {
  const [catalog, setCatalog] = useState([]);
  const [selected, setSelected] = useState("bank-change");
  const [run, setRun] = useState(0);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const [finding, setFinding] = useState(null);
  const [showTimeline, setShowTimeline] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/demo/scenarios", { signal: controller.signal })
      .then(r => { if (!r.ok) throw new Error("Could not load the scenario catalog."); return r.json(); })
      .then(setCatalog)
      .catch(e => { if (e.name !== "AbortError") setError(e.message); });
    return () => controller.abort();
  }, [catalogAttempt]);

  useEffect(() => {
    const controller = new AbortController();
    setResult(null); setError(""); setFinding(null); setShowTimeline(false);
    fetch("/api/demo/scenarios/" + selected + "/run", { method: "POST", signal: controller.signal })
      .then(r => { if (!r.ok) throw new Error("The scenario service is unavailable. Check that the API is running."); return r.json(); })
      .then(setResult)
      .catch(e => { if (e.name !== "AbortError") setError(e.message || "Could not run the scenario."); });
    return () => controller.abort();
  }, [selected, run]);

  const scenario = catalog.find(s => s.id === selected);
  const decision = result?.decision;
  const cited = finding === null ? [] : decision?.findings[finding]?.events || [];
  function select(id) {
    if (id === selected) setRun(n => n + 1);
    else setSelected(id);
  }

  return <main className="lab-layout">
    <section className="intro">
      <div className="eyebrow"><span className="eyebrow-line" /> PAYMENT RISK OPERATIONS</div>
      <h1>Payment risk workspace</h1>
      <p>Investigate payment decisions with traceable evidence. Explore a simulated case or open your workspace to manage payments.</p>
    </section>

    <div className="lab-grid">
      <aside className="scenario-sidebar">
        <div className="sidebar-heading"><div><span className="section-kicker">EXPLORER</span><h2>Scenario lab</h2></div><Icon name="layers" size={21} /></div>
        <p className="sidebar-help">Choose a case to inspect its decision.</p>
        <div className="scenario-list">
          {catalog.map((item, index) => <button key={item.id} className={"scenario-option" + (selected === item.id ? " selected" : "")}
            onClick={() => select(item.id)} aria-pressed={selected === item.id}>
            <span className="scenario-icon"><Icon name={item.id === "bank-change" ? "bank" : item.id === "policy-change" ? "sliders" : "check"} size={19} /></span>
            <span className="scenario-copy"><strong>{item.title}</strong><small>{item.category}</small></span>
            <Icon name="chevron" size={15} />
          </button>)}
        </div>
        <div className="sandbox-note"><Icon name="lock" size={17} /><span>Isolated simulation<br/><small>No real payments are made.</small></span></div>
      </aside>

      <section className="case-panel" aria-live="polite">
        <div className="case-header">
          <div><span className="section-kicker">CASE INVESTIGATION</span><h2>{scenario?.title || "Bank account takeover"}</h2>
            <p>{scenario?.description || "Loading scenario details."}</p></div>
          <button className="primary-button" onClick={() => setRun(n => n + 1)} disabled={!result}>
            <Icon name="refresh" size={16} /> Run scenario
          </button>
        </div>
        {error && <div className="error-box" role="alert">{error} <button onClick={() => { setCatalogAttempt(n => n + 1); setRun(n => n + 1); }}>Retry</button></div>}
        {!result && !error && <div className="loading">Evaluating scenario…</div>}
        {result && <>
          <div className="decision-card">
            <div className={"score-ring " + decision.action.toLowerCase()} style={{ "--score": decision.score + "%" }}>
              <div><strong>{decision.score}</strong><small> / 100</small></div>
            </div>
            <div className="decision-copy">
              <span className={"decision-badge " + decision.action.toLowerCase()}><Icon name={decision.action === "ALLOW" ? "check" : "alert"} size={14} /> {decision.action}</span>
              <h3>{decision.action === "HOLD" ? "Payment blocked" : decision.action === "REVIEW" ? "Independent review required" : "Payment permitted"}</h3>
              <p>{result.scenario.explanation}</p>
            </div>
          </div>
          <div className="payment-strip">
            <div><span>Vendor</span><strong>{result.scenario.vendor}</strong></div>
            <div><span>Amount</span><strong>{money(result.scenario.amount)}</strong></div>
            <div><span>Destination</span><strong>{result.scenario.account}</strong></div>
            <div><span>Approvals</span><strong>{decision.approval_count} of {decision.required_approvals}</strong></div>
          </div>
          <section className="evidence-section">
            <div className="section-heading"><div><span className="section-kicker">DECISION EVIDENCE</span><h3>Risk signals</h3></div>
              <span className="count-pill">{decision.findings.length} {decision.findings.length === 1 ? "signal" : "signals"}</span></div>
            {decision.findings.length === 0 ? <div className="clear-state"><Icon name="check" size={18} /> No risk rules triggered.</div> :
              <div className="finding-list">{decision.findings.map((f, index) => <div className="finding-item" key={f.rule + index}>
                <button className="finding-button" onClick={() => setFinding(finding === index ? null : index)} aria-expanded={finding === index}>
                  <span className="finding-icon"><Icon name="alert" size={17} /></span>
                  <span className="finding-text"><strong>{ruleNames[f.rule] || f.rule}</strong><small>{f.reason}</small></span>
                  <span className="points">+{f.points}</span><Icon name="chevron" size={16} />
                </button>
                {finding === index && <div className="inline-evidence"><strong>Supporting events</strong>
                  {result.timeline.filter(e => cited.includes(e.id)).map(e => <div key={e.id}>{time(e.ts)} UTC · {labels[e.type] || e.type} · {e.actor}</div>)}
                </div>}
              </div>)}</div>}
          </section>
          <section className="audit-section">
            <div className="audit-line"><span className="audit-icon"><Icon name="shield" size={20} /></span>
              <div><strong>Audit evidence verified</strong><small>{result.audit.entries} linked events · {result.audit.tamper_detected ? "Alteration detected in test" : "Alteration test failed"}</small></div>
              <button className="text-button" onClick={() => setShowTimeline(v => !v)} aria-expanded={showTimeline}>{showTimeline ? "Hide timeline" : "View timeline"} <Icon name="arrow" size={15} /></button>
            </div>
            {showTimeline && <ol className="timeline">{result.timeline.map(e => <li key={e.id}>
              <time>{time(e.ts)} UTC</time><strong>{labels[e.type] || e.type}</strong><span>{e.actor} · {e.role.replaceAll("_", " ")}</span>
            </li>)}</ol>}
          </section>
        </>}
      </section>
    </div>
    <footer className="lab-footer"><span>PayWitness</span><span>Simulation data · Decisions use the workspace risk engine</span></footer>
  </main>;
}
