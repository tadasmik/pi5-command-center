import { Eye, EyeOff, FlaskConical } from "lucide-react";

import type { TabId } from "../types";

const TABS: { id: TabId; label: string }[] = [
  { id: "infra", label: "Infra & SOC" },
  { id: "mission", label: "Mission Control" },
  { id: "studio", label: "Dev Studio" },
  { id: "automations", label: "Automations" },
];

type Props = {
  tab: TabId;
  demo: boolean;
  database: string;
  privacy: boolean;
  busy: boolean;
  onTab: (tab: TabId) => void;
  onDemo: (enabled: boolean) => void;
  onPrivacy: (enabled: boolean) => void;
};

export function Header({ tab, demo, database, privacy, busy, onTab, onDemo, onPrivacy }: Props) {
  return (
    <header className="sticky top-0 z-20 border-b border-noc-line bg-[#0b0f17]/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-3 px-4 py-3">
        <div className="mr-2 flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-sm bg-noc-accent" aria-hidden />
          <div>
            <div className="text-sm font-semibold tracking-[0.14em]">PI5 COMMAND CENTER</div>
            <div className="text-[11px] uppercase tracking-wider text-noc-muted">v0.1 · {database}</div>
          </div>
        </div>
        <nav className="flex flex-1 flex-wrap gap-1" aria-label="Sections">
          {TABS.map((item) => {
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onTab(item.id)}
                className={`rounded px-3 py-1.5 text-sm ${
                  active ? "bg-noc-card text-noc-accent" : "text-noc-muted hover:text-noc-text"
                }`}
                aria-current={active ? "page" : undefined}
              >
                {item.label}
              </button>
            );
          })}
        </nav>
        <button
          type="button"
          aria-pressed={privacy}
          onClick={() => onPrivacy(!privacy)}
          className={`inline-flex items-center gap-2 rounded border px-3 py-1.5 text-sm ${
            privacy ? "border-noc-accent/70 text-noc-accent" : "border-noc-line text-noc-muted"
          }`}
        >
          {privacy ? <EyeOff size={15} /> : <Eye size={15} />}
          {privacy ? "Privacy on" : "Screenshot privacy"}
        </button>
        <button
          type="button"
          aria-pressed={demo}
          disabled={busy}
          onClick={() => onDemo(!demo)}
          className={`inline-flex items-center gap-2 rounded border px-3 py-1.5 text-sm disabled:opacity-60 ${
            demo ? "border-amber-400/80 text-amber-200" : "border-noc-line text-noc-muted"
          }`}
        >
          <FlaskConical size={15} />
          {demo ? "Demo on" : "Demo off"}
        </button>
      </div>
    </header>
  );
}
