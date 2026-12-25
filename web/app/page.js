"use client";
import { useState } from "react";
import ScenarioLab from "./scenario-lab";
import Workspace from "./workspace";
import { Icon } from "./ui";

export default function Page() {
  const [view, setView] = useState("lab");
  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <button className="brand" onClick={() => setView("lab")} aria-label="PayWitness home">
            <span className="brand-mark"><Icon name="shield" size={25} /></span>
            <span>PayWitness</span>
          </button>
          <span className="header-divider" />
          <nav className="main-nav" aria-label="Main navigation">
            <button className={view === "lab" ? "nav-active" : ""} onClick={() => setView("lab")} aria-current={view === "lab" ? "page" : undefined}>
              <Icon name="layers" size={17} /> Scenario lab
            </button>
            <button className={view === "workspace" ? "nav-active" : ""} onClick={() => setView("workspace")} aria-current={view === "workspace" ? "page" : undefined}>
              <Icon name="grid" size={17} /> Workspace
            </button>
          </nav>
          <span className="environment"><span className="status-dot" /> Demo environment</span>
        </div>
      </header>
      {view === "lab" ? <ScenarioLab /> : <div className="workspace-wrap"><Workspace /></div>}
    </div>
  );
}
