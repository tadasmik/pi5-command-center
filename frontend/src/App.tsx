import { useEffect, useState } from "react";

import { getJson, postJson } from "./api";
import { Header } from "./components/Header";
import { InfraTab } from "./components/InfraTab";
import { PlaceholderTab } from "./components/PlaceholderTab";
import type { DemoMode, TabId } from "./types";

const PRIVACY_KEY = "pi5-privacy";

export default function App() {
  const [tab, setTab] = useState<TabId>("infra");
  const [demo, setDemo] = useState(false);
  const [database, setDatabase] = useState("command_center.db");
  const [privacy, setPrivacy] = useState(() => localStorage.getItem(PRIVACY_KEY) === "1");
  const [busy, setBusy] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const [error, setError] = useState("");

  useEffect(() => {
    localStorage.setItem(PRIVACY_KEY, privacy ? "1" : "0");
  }, [privacy]);

  useEffect(() => {
    getJson<DemoMode>("/api/v1/demo-mode")
      .then((body) => {
        setDemo(body.enabled);
        setDatabase(body.database);
      })
      .catch(() => setError("API unreachable on 127.0.0.1:8080"));
  }, []);

  async function toggleDemo(next: boolean) {
    setBusy(true);
    setError("");
    try {
      const body = await postJson<DemoMode>("/api/v1/demo-mode", { enabled: next });
      setDemo(body.enabled);
      setDatabase(body.database);
      setReloadKey((value) => value + 1);
    } catch {
      setError("Could not toggle DEMO MODE");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-noc-bg text-noc-text">
      <Header
        tab={tab}
        demo={demo}
        database={database}
        privacy={privacy}
        busy={busy}
        onTab={setTab}
        onDemo={toggleDemo}
        onPrivacy={setPrivacy}
      />
      {demo ? (
        <div className="border-b border-amber-700/60 bg-amber-500/15 px-4 py-2 text-sm text-amber-200">
          <strong className="tracking-wide">DEMO MODE</strong>
          <span className="ml-2 text-amber-100/90">
            Synthetic data from data/demo.db. Live command_center.db is not modified.
          </span>
        </div>
      ) : null}
      {error ? (
        <div className="border-b border-noc-alert/40 bg-noc-alert/10 px-4 py-2 text-sm text-noc-alert">{error}</div>
      ) : null}
      <main className="mx-auto max-w-7xl px-4 py-5">
        {tab === "infra" ? <InfraTab privacy={privacy} reloadKey={reloadKey} /> : null}
        {tab === "mission" ? (
          <PlaceholderTab
            title="OpenClaw Mission Control"
            milestone="v0.2"
            detail="Gateway status, file-integrity hashes, and the allowlisted action runner ship in the next milestone."
          />
        ) : null}
        {tab === "studio" ? (
          <PlaceholderTab
            title="Dev Studio"
            milestone="v0.3"
            detail="Project runner, sandboxed QA, and the log dropzone are not part of v0.1."
          />
        ) : null}
        {tab === "automations" ? (
          <PlaceholderTab
            title="Automations & Watchers"
            milestone="v0.4"
            detail="ATS Job Radar, CISA KEV, custom watchers, and the inbox ship in v0.4."
          />
        ) : null}
      </main>
    </div>
  );
}
