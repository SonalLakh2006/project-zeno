import React, { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Compass, ExternalLink, Search } from "lucide-react";
import { apiRequest } from "../../api/client";

export function RoadmapPage() {
  const [query, setQuery] = useState("");
  const [domains, setDomains] = useState<any[]>([]);
  const [pathways, setPathways] = useState<any[]>([]);
  const [domainFilter, setDomainFilter] = useState("");
  const [active, setActive] = useState<any>(null);
  const [draft, setDraft] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = async () => {
    const [d, p, rm] = await Promise.all([
      apiRequest("/careers/domains"),
      apiRequest("/careers/pathways"),
      apiRequest("/careers/roadmaps/active"),
    ]);
    setDomains(d);
    setPathways(p);
    setActive(rm.active);
    setDraft(rm.draft);
  };

  useEffect(() => {
    load();
  }, []);

  const createDraft = async (payload: { query?: string; pathway_code?: string }) => {
    setError("");
    setBusy(true);
    try {
      const rm = await apiRequest("/careers/roadmaps/draft", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setDraft(rm);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const activate = async (id: string) => {
    setBusy(true);
    try {
      await apiRequest(`/careers/roadmaps/${id}/activate`, { method: "POST" });
      await load();
    } finally {
      setBusy(false);
    }
  };

  const toggleMilestone = async (ms: any) => {
    const next = ms.status === "completed" ? "not_started" : "completed";
    await apiRequest(`/careers/milestones/${ms.id}`, { method: "PATCH", body: JSON.stringify({ status: next }) });
    await load();
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (query.trim()) createDraft({ query });
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Universal Career Intelligence Engine</p>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">Career Pathway &amp; Roadmap</h1>
        <p className="text-sm text-zeno-muted mt-1">Tell ZENO where you want to go — ZENO maps prerequisites, official exams, obstacles, and alternative paths.</p>
      </div>

      {/* Free-text goal prompt */}
      <form onSubmit={handleSubmit} className="zeno-card p-5 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="absolute left-3.5 top-3 h-4 w-4 text-zeno-muted" />
          <input
            className="zeno-input pl-10"
            placeholder='Try: "B.Ed teacher", "D.El.Ed", "NTT", "Doctor", "AI engineer", "MBA", "IAS officer", "Lawyer", "Nursing"'
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <button type="submit" disabled={busy || !query.trim()} className="zeno-btn-primary shrink-0">
          {busy ? "Mapping…" : "Generate draft roadmap"}
        </button>
      </form>
      {error && <div className="rounded-xl border border-zeno-rose/30 bg-zeno-rose/10 px-4 py-3 text-sm text-zeno-rose">{error}</div>}

      {/* Draft Review & Goal-Switch Impact Preview */}
      {draft && (
        <div className="zeno-card border-zeno-accent/40 p-6 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
            <div>
              <span className="rounded-full bg-zeno-accent-soft px-2.5 py-0.5 text-[11px] font-bold uppercase text-zeno-accent">
                Draft Roadmap — Review Before Activating
              </span>
              <h2 className="text-xl font-bold mt-2">{draft.title}</h2>
              <p className="text-xs text-zeno-muted mt-1">
                From: {draft.current_position} · Estimated duration: {draft.estimated_total_weeks} weeks · Current readiness: {draft.readiness_score}%
              </p>
            </div>
            <button onClick={() => activate(draft.id)} disabled={busy} className="zeno-btn-primary shrink-0">
              Approve &amp; activate
            </button>
          </div>

          {draft.change_summary?.is_goal_switch && (
            <div className="rounded-xl border border-zeno-amber/30 bg-zeno-amber/10 p-4 text-xs space-y-1.5">
              <div className="font-bold text-zeno-amber flex items-center gap-1.5">
                <AlertTriangle className="h-4 w-4" /> Switching career goal from {draft.change_summary.previous_roadmap_title}
              </div>
              <p className="text-zeno-muted">
                Your existing active roadmap stays safe until you approve. Reusable skills: {draft.change_summary.reusable_competencies?.length || 0} · New competencies required: {draft.change_summary.new_competencies_count}.
              </p>
            </div>
          )}

          <div className="grid sm:grid-cols-2 gap-4 text-xs">
            <div className="rounded-xl bg-zeno-elevated/60 p-4 space-y-1">
              <div className="font-bold uppercase tracking-wide text-zeno-muted">Eligibility</div>
              <p>{draft.eligibility_summary}</p>
            </div>
            <div className="rounded-xl bg-zeno-elevated/60 p-4 space-y-1">
              <div className="font-bold uppercase tracking-wide text-zeno-muted">Key Examinations</div>
              <ul className="list-disc pl-4 space-y-0.5">
                {(draft.required_exams || []).map((ex: string) => <li key={ex}>{ex}</li>)}
              </ul>
            </div>
          </div>

          <div className="space-y-2">
            {draft.milestones.slice(0, 6).map((m: any) => (
              <div key={m.id} className="flex items-center justify-between text-xs border-b border-zeno-border pb-2">
                <span><strong>Stage {m.stage_order}:</strong> {m.title}</span>
                <span className="text-zeno-muted">{m.estimated_hours}h</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Active Roadmap */}
      {active && (
        <div className="zeno-card p-6 space-y-5">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <span className="rounded-full bg-zeno-teal/15 px-2.5 py-0.5 text-[11px] font-bold uppercase text-zeno-teal">Active Roadmap</span>
              <h2 className="text-xl font-bold mt-2">{active.title}</h2>
              <p className="text-xs text-zeno-muted mt-0.5">Progress: {active.progress_percent}% · Evidence-backed readiness: {active.readiness_score}%</p>
            </div>
            <div className="flex flex-wrap gap-2">
              {(active.official_sources || []).map((s: any) => (
                <a key={s.url} href={s.url} target="_blank" rel="noreferrer" className="zeno-btn-secondary py-1.5 text-xs">
                  {s.name} <ExternalLink className="h-3 w-3" />
                </a>
              ))}
            </div>
          </div>

          <div className="space-y-2.5">
            {active.milestones.map((m: any) => (
              <div key={m.id} className="flex items-start justify-between gap-3 rounded-xl border border-zeno-border p-3.5">
                <div className="flex items-start gap-3">
                  <button onClick={() => toggleMilestone(m)} className="mt-0.5" aria-label="Toggle milestone">
                    <CheckCircle2 className={`h-5 w-5 ${m.status === "completed" ? "text-zeno-teal" : "text-zeno-border hover:text-zeno-accent"}`} />
                  </button>
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[11px] font-semibold uppercase text-zeno-muted">Stage {m.stage_order}</span>
                      <span className="rounded bg-zeno-elevated px-1.5 py-0.5 text-[10px] font-medium capitalize text-zeno-muted">{m.milestone_type}</span>
                    </div>
                    <div className={`text-sm font-semibold mt-0.5 ${m.status === "completed" ? "line-through text-zeno-muted" : ""}`}>{m.title}</div>
                    {m.prerequisites?.length > 0 && (
                      <div className="text-[11px] text-zeno-muted mt-1">Prerequisites: {m.prerequisites.join(", ")}</div>
                    )}
                  </div>
                </div>
                <span className="text-xs text-zeno-muted shrink-0">{m.due_date}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Global Pathway Explorer */}
      <div className="space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <h2 className="text-lg font-bold flex items-center gap-2"><Compass className="h-5 w-5 text-zeno-accent" /> Explore Global Career Pathways ({pathways.length})</h2>
          <select className="zeno-input sm:w-64 py-1.5 text-xs" value={domainFilter} onChange={(e) => setDomainFilter(e.target.value)}>
            <option value="">All education domains</option>
            {domains.map((d) => (
              <option key={d.code} value={d.code}>{d.name}</option>
            ))}
          </select>
        </div>
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {pathways
            .filter((p) => !domainFilter || p.domain_code === domainFilter)
            .map((p) => (
              <div key={p.code} className="zeno-card p-5 flex flex-col justify-between gap-4">
                <div>
                  <span className="rounded-full bg-zeno-elevated px-2.5 py-0.5 text-[11px] font-semibold uppercase text-zeno-muted">
                    {p.domain_code.replace(/_/g, " ")} · {p.country}
                  </span>
                  <h3 className="text-base font-bold mt-2">{p.title}</h3>
                  <p className="text-xs text-zeno-muted mt-1 line-clamp-3">{p.summary}</p>
                </div>
                <button onClick={() => createDraft({ pathway_code: p.code })} disabled={busy} className="zeno-btn-secondary w-full py-2 text-xs">
                  Draft this roadmap
                </button>
              </div>
            ))}
        </div>
      </div>

      {/* Education Domain Registry */}
      <div className="space-y-3">
        <h2 className="text-lg font-bold">Supported Education Systems Registry</h2>
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {domains.map((d) => (
            <div key={d.code} className="zeno-card p-4 space-y-2">
              <div className="font-bold text-sm">{d.name}</div>
              <p className="text-xs text-zeno-muted">{d.description}</p>
              <div className="flex flex-wrap gap-1.5 pt-1">
                {d.systems.map((s: any) => (
                  <span key={s.code} className="rounded bg-zeno-elevated px-2 py-0.5 text-[10px] font-medium text-zeno-muted">{s.name}</span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
