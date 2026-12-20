import { useEffect, useState } from "react";

import { getJson, postJson, putJson } from "../api";
import type { DropzoneResult, QaResult, StudioFile, StudioProject } from "../types";

type Props = { privacy: boolean; reloadKey: number; demo: boolean };

export function StudioTab({ privacy, reloadKey, demo }: Props) {
  const [projects, setProjects] = useState<StudioProject[]>([]);
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<StudioProject | null>(null);
  const [files, setFiles] = useState<StudioFile[]>([]);
  const [spec, setSpec] = useState("");
  const [slug, setSlug] = useState("");
  const [name, setName] = useState("");
  const [qa, setQa] = useState<QaResult | null>(null);
  const [parsed, setParsed] = useState<DropzoneResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function refresh(nextSlug = selected) {
    const listed = await getJson<{ projects: StudioProject[] }>("/api/v1/studio/projects");
    setProjects(listed.projects);
    const slugToLoad = nextSlug || listed.projects[0]?.slug || "";
    setSelected(slugToLoad);
    if (!slugToLoad) {
      setDetail(null);
      setFiles([]);
      setSpec("");
      return;
    }
    const [project, fileList] = await Promise.all([
      getJson<StudioProject>(`/api/v1/studio/projects/${slugToLoad}`),
      getJson<{ files: StudioFile[] }>(`/api/v1/studio/projects/${slugToLoad}/files`),
    ]);
    setDetail(project);
    setSpec(project.spec || "");
    setFiles(fileList.files);
  }

  useEffect(() => {
    let cancelled = false;
    refresh()
      .catch(() => {
        if (!cancelled) setError("Dev Studio API request failed");
      });
    return () => {
      cancelled = true;
    };
    // refresh identity changes with demo and privacy via reloadKey
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reloadKey, demo]);

  async function createProject() {
    setBusy(true);
    setError("");
    try {
      const created = await postJson<StudioProject>("/api/v1/studio/projects", { slug, name: name || slug });
      setSlug("");
      setName("");
      await refresh(created.slug);
    } catch {
      setError("Could not create that project. Use a lowercase slug.");
    } finally {
      setBusy(false);
    }
  }

  async function saveSpec() {
    if (!selected) return;
    setBusy(true);
    setError("");
    try {
      const saved = await putJson<StudioProject>(`/api/v1/studio/projects/${selected}/spec`, { content: spec });
      setDetail(saved);
      setSpec(saved.spec || "");
    } catch {
      setError("Could not save spec.md");
    } finally {
      setBusy(false);
    }
  }

  async function runQa() {
    if (!selected) return;
    setBusy(true);
    setError("");
    try {
      setQa(await postJson<QaResult>(`/api/v1/studio/projects/${selected}/run-qa`, {}));
    } catch {
      setError("QA request failed");
    } finally {
      setBusy(false);
    }
  }

  async function parseFile(file: File) {
    setBusy(true);
    setError("");
    try {
      const body = new FormData();
      body.set("file", file);
      const redact = privacy ? "true" : "false";
      const response = await fetch(`/api/v1/studio/dropzone/parse?redact=${redact}`, { method: "POST", body });
      if (!response.ok) throw new Error(String(response.status));
      setParsed((await response.json()) as DropzoneResult);
    } catch {
      setError("Could not parse that upload");
    } finally {
      setBusy(false);
    }
  }

  async function loadSample(sample: "nmap" | "wazuh") {
    setBusy(true);
    setError("");
    try {
      const redact = privacy ? "true" : "false";
      setParsed(await postJson<DropzoneResult>(`/api/v1/studio/dropzone/sample?redact=${redact}`, { sample }));
    } catch {
      setError("Sample parse failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      {error ? <p className="text-sm text-noc-alert">{error}</p> : null}
      <section className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <div className="rounded-lg border border-noc-line bg-noc-card p-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">Projects</h2>
          <ul className="mt-3 space-y-1">
            {projects.length === 0 ? <li className="text-sm text-noc-muted">No projects yet.</li> : null}
            {projects.map((project) => (
              <li key={project.slug}>
                <button
                  type="button"
                  onClick={() => refresh(project.slug).catch(() => setError("Could not open project"))}
                  className={`w-full rounded px-2 py-1.5 text-left text-sm ${
                    selected === project.slug ? "bg-noc-bg text-noc-accent" : "text-noc-text"
                  }`}
                >
                  {project.name}
                  <span className="mt-0.5 block text-[11px] text-noc-muted">{project.slug}</span>
                </button>
              </li>
            ))}
          </ul>
          <form
            className="mt-4 space-y-2"
            onSubmit={(event) => {
              event.preventDefault();
              void createProject();
            }}
          >
            <input
              value={slug}
              onChange={(event) => setSlug(event.target.value)}
              placeholder="slug"
              className="w-full rounded border border-noc-line bg-noc-bg px-2 py-1.5 text-sm"
            />
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="name"
              className="w-full rounded border border-noc-line bg-noc-bg px-2 py-1.5 text-sm"
            />
            <button type="submit" disabled={busy || !slug} className="rounded border border-noc-line px-3 py-1.5 text-sm">
              Create
            </button>
          </form>
        </div>
        <div className="space-y-4">
          <section className="rounded-lg border border-noc-line bg-noc-card p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-lg font-semibold">{detail?.name || "Spec"}</h2>
              <p className="text-xs text-noc-muted">{detail?.location || "dev-studio"} · {detail?.status || "—"}</p>
            </div>
            <textarea
              value={spec}
              onChange={(event) => setSpec(event.target.value)}
              className="mt-3 h-48 w-full rounded border border-noc-line bg-noc-bg p-3 font-mono text-sm"
            />
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" disabled={busy || !selected} onClick={() => void saveSpec()} className="rounded border border-noc-line px-3 py-1.5 text-sm">
                Save spec
              </button>
              <button type="button" disabled={busy || !selected} onClick={() => void runQa()} className="rounded border border-noc-accent/60 px-3 py-1.5 text-sm text-noc-accent">
                Run QA
              </button>
            </div>
            {qa ? (
              <div className="mt-3">
                <p className="text-xs text-noc-muted">
                  sandbox {qa.sandbox} · exit {qa.exit_code} · docker {qa.docker_available ? "ready" : "unavailable"}
                </p>
                <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap rounded border border-noc-line bg-noc-bg p-3 text-xs">
                  {qa.output}
                </pre>
                {qa.setup.length ? (
                  <div className="mt-2 text-xs text-noc-warn">
                    <p>Docker socket is not available to this user. Static QA did not execute project code.</p>
                    <ul className="mt-1 list-disc pl-4">
                      {qa.setup.map((line) => (
                        <li key={line} className="font-mono">{line}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </div>
            ) : null}
          </section>
          <section className="rounded-lg border border-noc-line bg-noc-card p-4">
            <h3 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">Files</h3>
            <ul className="mt-2 space-y-1 text-sm">
              {files.length === 0 ? <li className="text-noc-muted">No files.</li> : null}
              {files.map((file) => (
                <li key={file.path} className="flex justify-between gap-3 font-mono text-xs">
                  <span>{file.path}</span>
                  <span className="text-noc-muted">{file.kind === "file" ? `${file.size} B` : file.kind}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </section>
      <section className="rounded-lg border border-noc-line bg-noc-card p-4">
        <h3 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">Dropzone</h3>
        <p className="mt-1 text-xs text-noc-muted">Nmap XML or Wazuh JSON, 5MB max. XML is parsed without external entities.</p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input
            type="file"
            accept=".xml,.json,application/xml,application/json,text/xml"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void parseFile(file);
            }}
          />
          {demo ? (
            <>
              <button type="button" disabled={busy} onClick={() => void loadSample("nmap")} className="rounded border border-noc-line px-3 py-1.5 text-sm">
                Sample nmap
              </button>
              <button type="button" disabled={busy} onClick={() => void loadSample("wazuh")} className="rounded border border-noc-line px-3 py-1.5 text-sm">
                Sample Wazuh
              </button>
            </>
          ) : null}
        </div>
        {parsed ? (
          <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap rounded border border-noc-line bg-noc-bg p-3 text-xs">
            {parsed.markdown}
          </pre>
        ) : null}
      </section>
    </div>
  );
}
