import { useEffect, useState } from "react";

import { getJson, postJson } from "../api";

type Props = { privacy: boolean; reloadKey: number; demo: boolean };
type Board = { provider: string; slug: string; enabled?: boolean };
type Watcher = {
  id: number;
  name: string;
  watcher_type: string;
  config: { boards?: Board[]; url?: string };
  enabled: boolean;
  delivery_mode: string;
  last_status: string | null;
};
type Item = {
  id: number;
  title: string;
  summary: string | null;
  url: string | null;
  category: string | null;
  status: string | null;
  track: string | null;
  lane: string | null;
  score: number | null;
  filter_reason: string | null;
  watcher_type?: string;
};
type Application = {
  id: number;
  company: string;
  role: string;
  url: string | null;
  resume_track: string | null;
  status: string;
  follow_up_due: boolean;
};
type Note = { id: number; content: string; tags: string | null; pinned: number };
type Section = "feed" | "boards" | "uptime" | "brief" | "tracker" | "inbox";

const SECTIONS: { id: Section; label: string }[] = [
  { id: "feed", label: "Job radar" },
  { id: "boards", label: "Boards" },
  { id: "uptime", label: "Uptime" },
  { id: "brief", label: "Morning brief" },
  { id: "tracker", label: "Tracker" },
  { id: "inbox", label: "Inbox" },
];

export function AutomationsTab({ privacy, reloadKey, demo }: Props) {
  const [section, setSection] = useState<Section>("feed");
  const [watchers, setWatchers] = useState<Watcher[]>([]);
  const [items, setItems] = useState<Item[]>([]);
  const [filtered, setFiltered] = useState(false);
  const [applications, setApplications] = useState<Application[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [brief, setBrief] = useState("");
  const [note, setNote] = useState("");
  const [provider, setProvider] = useState("greenhouse");
  const [slug, setSlug] = useState("");
  const [validation, setValidation] = useState("");
  const [error, setError] = useState("");

  const ats = watchers.find((watcher) => watcher.watcher_type === "ats");

  async function load() {
    const [watcherBody, itemBody, appBody, noteBody] = await Promise.all([
      getJson<{ watchers: Watcher[] }>("/api/v1/automations/watchers"),
      getJson<{ items: Item[] }>(`/api/v1/automations/items?status=${filtered ? "filtered" : "new"}`),
      getJson<{ applications: Application[] }>("/api/v1/automations/applications"),
      getJson<{ notes: Note[] }>("/api/v1/automations/inbox"),
    ]);
    setWatchers(watcherBody.watchers);
    setItems(itemBody.items);
    setApplications(appBody.applications);
    setNotes(noteBody.notes);
  }

  useEffect(() => {
    let cancelled = false;
    load().catch(() => {
      if (!cancelled) setError("Automations API request failed");
    });
    return () => {
      cancelled = true;
    };
  }, [reloadKey, demo, filtered]);

  async function toggleWatcher(watcher: Watcher) {
    await fetch(`/api/v1/automations/watchers/${watcher.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: !watcher.enabled }),
    });
    await load();
  }

  async function runWatcher(watcher: Watcher) {
    setError("");
    const result = await postJson<{ ok: boolean; inserted?: number; error?: string }>(
      `/api/v1/automations/watchers/${watcher.id}/run`,
      {},
    );
    if (!result.ok) setError(result.error || "Watcher run failed");
    await load();
  }

  async function validateBoard() {
    setValidation("");
    try {
      const result = await postJson<{ ok: boolean; jobs: number; error: string | null }>(
        "/api/v1/automations/boards/validate",
        { provider, slug },
      );
      setValidation(result.ok ? `Board ok · ${result.jobs} jobs` : result.error || "Board check failed");
    } catch {
      setValidation("Board check failed");
    }
  }

  async function saveBoard() {
    if (!ats || !slug) return;
    const boards = [...(ats.config.boards || []), { provider, slug, enabled: true }];
    await fetch(`/api/v1/automations/watchers/${ats.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ config: { ...ats.config, boards } }),
    });
    setSlug("");
    await load();
  }

  async function markApplied(item: Item) {
    await postJson(`/api/v1/automations/applications/from-item/${item.id}`, {});
    await load();
  }

  async function dismiss(item: Item) {
    await fetch(`/api/v1/automations/items/${item.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: "dismissed" }),
    });
    await load();
  }

  async function previewBrief(dryRun: boolean) {
    const result = await postJson<{ markdown: string }>(
      `/api/v1/automations/morning-brief/run?dry_run=${dryRun ? "true" : "false"}`,
      {},
    );
    setBrief(result.markdown);
    if (!dryRun) await load();
  }

  async function addNote() {
    if (!note.trim()) return;
    await postJson("/api/v1/automations/inbox", { content: note, tags: "ui", pinned: false });
    setNote("");
    await load();
  }

  const jobs = items.filter((item) => (filtered ? item.status === "filtered" : item.category === "job"));
  const uptime = items.filter((item) => item.category === "uptime" || (item.title || "").startsWith("service:") || (item.title || "").startsWith("peer:"));

  return (
    <div className="space-y-4">
      {error ? <p className="text-sm text-noc-alert">{error}</p> : null}
      <div className="flex flex-wrap gap-1">
        {SECTIONS.map((entry) => (
          <button
            key={entry.id}
            type="button"
            onClick={() => setSection(entry.id)}
            className={`rounded px-3 py-1.5 text-sm ${section === entry.id ? "bg-noc-card text-noc-accent" : "text-noc-muted"}`}
          >
            {entry.label}
          </button>
        ))}
      </div>

      {section === "boards" || section === "uptime" ? (
        <section className="rounded-lg border border-noc-line bg-noc-card p-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">Watchers</h2>
          <ul className="mt-3 space-y-2">
            {watchers.map((watcher) => (
              <li key={watcher.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-noc-line px-3 py-2">
                <div>
                  <div className="text-sm font-semibold">{watcher.name}</div>
                  <div className="text-[11px] text-noc-muted">
                    {watcher.watcher_type} · {watcher.delivery_mode} · {watcher.last_status || "new"}
                  </div>
                </div>
                <div className="flex gap-2">
                  <button type="button" onClick={() => void toggleWatcher(watcher)} className="rounded border border-noc-line px-2 py-1 text-xs">
                    {watcher.enabled ? "Enabled" : "Disabled"}
                  </button>
                  <button type="button" onClick={() => void runWatcher(watcher)} className="rounded border border-noc-line px-2 py-1 text-xs">
                    Run
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {section === "boards" && ats ? (
        <section className="rounded-lg border border-noc-line bg-noc-card p-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">Board manager</h2>
          <p className="mt-1 text-xs text-noc-muted">{(ats.config.boards || []).length} boards · validate before saving a new slug</p>
          <ul className="mt-3 grid gap-1 sm:grid-cols-2">
            {(ats.config.boards || []).map((board) => (
              <li key={`${board.provider}:${board.slug}`} className="font-mono text-xs text-noc-text">
                {board.provider}/{board.slug}
              </li>
            ))}
          </ul>
          <div className="mt-3 flex flex-wrap gap-2">
            <select value={provider} onChange={(event) => setProvider(event.target.value)} className="rounded border border-noc-line bg-noc-bg px-2 py-1 text-sm">
              <option value="greenhouse">greenhouse</option>
              <option value="lever">lever</option>
              <option value="ashby">ashby</option>
              <option value="smartrecruiters">smartrecruiters</option>
            </select>
            <input value={slug} onChange={(event) => setSlug(event.target.value)} placeholder="board slug" className="rounded border border-noc-line bg-noc-bg px-2 py-1 text-sm" />
            <button type="button" onClick={() => void validateBoard()} className="rounded border border-noc-line px-3 py-1 text-sm">
              Validate board
            </button>
            <button type="button" onClick={() => void saveBoard()} className="rounded border border-noc-accent/50 px-3 py-1 text-sm text-noc-accent">
              Save board
            </button>
          </div>
          {validation ? <p className="mt-2 text-xs text-noc-muted">{validation}</p> : null}
        </section>
      ) : null}

      {section === "feed" ? (
        <section className="rounded-lg border border-noc-line bg-noc-card p-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">
              {filtered ? "Filtered out" : "Job radar"}
            </h2>
            <button type="button" onClick={() => setFiltered((value) => !value)} className="text-xs text-noc-accent">
              {filtered ? "Show matches" : "Filtered out audit"}
            </button>
          </div>
          <ul className="mt-3 space-y-2">
            {jobs.length === 0 ? <li className="text-sm text-noc-muted">No items in this view.</li> : null}
            {jobs.map((item) => (
              <li key={item.id} className="rounded border border-noc-line px-3 py-2">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="text-sm font-semibold">{item.title}</span>
                  <span className="font-mono text-xs text-noc-accent">{item.score ?? "—"}</span>
                </div>
                <p className="text-xs text-noc-muted">
                  {item.track || "other"} · {item.lane || "entry"} · {item.summary}
                </p>
                {item.filter_reason ? <p className="text-xs text-noc-warn">{item.filter_reason}</p> : null}
                <div className="mt-2 flex gap-2">
                  {item.url ? (
                    <a className="text-xs text-noc-accent" href={item.url}>
                      Open
                    </a>
                  ) : null}
                  {!filtered ? (
                    <>
                      <button type="button" onClick={() => void markApplied(item)} className="text-xs text-noc-text">
                        Mark applied
                      </button>
                      <button type="button" onClick={() => void dismiss(item)} className="text-xs text-noc-muted">
                        Dismiss
                      </button>
                    </>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {section === "uptime" ? (
        <section className="rounded-lg border border-noc-line bg-noc-card p-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">Uptime changes</h2>
          <p className="mt-1 text-xs text-noc-muted">
            Local checks only. Peer hostnames are shown{privacy ? " and any addresses stay redacted" : ""}. State changes alert immediately.
          </p>
          <ul className="mt-3 space-y-1 text-sm">
            {uptime.length === 0 ? <li className="text-noc-muted">No state changes yet. Run the uptime watcher after a transition.</li> : null}
            {uptime.map((item) => (
              <li key={item.id}>{item.title}</li>
            ))}
          </ul>
        </section>
      ) : null}

      {section === "brief" ? (
        <section className="rounded-lg border border-noc-line bg-noc-card p-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">08:00 morning brief</h2>
          <div className="mt-3 flex gap-2">
            <button type="button" onClick={() => void previewBrief(true)} className="rounded border border-noc-line px-3 py-1.5 text-sm">
              Preview
            </button>
            <button type="button" onClick={() => void previewBrief(false)} className="rounded border border-noc-accent/50 px-3 py-1.5 text-sm text-noc-accent">
              {demo ? "Mark sent (demo)" : "Send brief"}
            </button>
          </div>
          {brief ? <pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap rounded border border-noc-line bg-noc-bg p-3 text-xs">{brief}</pre> : null}
        </section>
      ) : null}

      {section === "tracker" ? (
        <section className="rounded-lg border border-noc-line bg-noc-card p-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">Applications</h2>
          <table className="mt-3 w-full text-left text-sm">
            <thead className="text-[11px] uppercase text-noc-muted">
              <tr>
                <th className="py-1">Company</th>
                <th>Role</th>
                <th>Track</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {applications.map((row) => (
                <tr key={row.id} className="border-t border-noc-line/70">
                  <td className="py-2">{row.company}</td>
                  <td>{row.role}</td>
                  <td className="text-noc-muted">{row.resume_track || "—"}</td>
                  <td className={row.follow_up_due ? "text-noc-warn" : ""}>
                    {row.status}
                    {row.follow_up_due ? " · follow up" : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : null}

      {section === "inbox" ? (
        <section className="rounded-lg border border-noc-line bg-noc-card p-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">Inbox</h2>
          <div className="mt-3 flex gap-2">
            <input value={note} onChange={(event) => setNote(event.target.value)} placeholder="Note" className="flex-1 rounded border border-noc-line bg-noc-bg px-2 py-1.5 text-sm" />
            <button type="button" onClick={() => void addNote()} className="rounded border border-noc-line px-3 py-1.5 text-sm">
              Add
            </button>
          </div>
          <ul className="mt-3 space-y-2">
            {notes.map((entry) => (
              <li key={entry.id} className="rounded border border-noc-line px-3 py-2 text-sm">
                {entry.pinned ? "Pinned · " : ""}
                {entry.content}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
