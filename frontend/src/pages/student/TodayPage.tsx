import React, { useEffect, useState } from "react";
import { Calendar, ChevronDown, ChevronUp, Clock, ExternalLink, Plus, RefreshCw } from "lucide-react";
import { apiRequest } from "../../api/client";

const STATUS_LABELS: Record<string, string> = {
  not_started: "Not Started",
  in_progress: "In Progress",
  completed: "Completed",
  partially_completed: "Partially Completed",
  difficult: "Difficult",
  rescheduled: "Rescheduled",
};

export function TodayPage() {
  const [plan, setPlan] = useState<any>(null);
  const [selectedDate, setSelectedDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [expanded, setExpanded] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showAdd, setShowAdd] = useState(false);
  const [newTask, setNewTask] = useState({ title: "", subject: "Self-directed", estimated_minutes: 30, learning_objective: "" });

  const loadToday = async () => {
    setBusy(true);
    try {
      const res = await apiRequest("/planner/today");
      setPlan(res);
      setSelectedDate(res.plan_date);
      if (res.tasks.length && !expanded) setExpanded(res.tasks[0].id);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    loadToday();
  }, []);

  const generateFor = async (dateStr: string) => {
    setBusy(true);
    try {
      const res = await apiRequest("/planner/generate", {
        method: "POST",
        body: JSON.stringify({ plan_date: dateStr, force_regenerate: true }),
      });
      setPlan(res);
      setSelectedDate(dateStr);
    } finally {
      setBusy(false);
    }
  };

  const updateTask = async (taskId: string, patch: Record<string, any>) => {
    await apiRequest(`/planner/tasks/${taskId}`, { method: "PATCH", body: JSON.stringify(patch) });
    const res = await apiRequest("/planner/generate", {
      method: "POST",
      body: JSON.stringify({ plan_date: selectedDate, force_regenerate: false }),
    });
    setPlan(res);
  };

  const addTask = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await apiRequest("/planner/tasks", { method: "POST", body: JSON.stringify(newTask) });
    setPlan(res);
    setShowAdd(false);
    setNewTask({ title: "", subject: "Self-directed", estimated_minutes: 30, learning_objective: "" });
  };

  const tomorrowStr = (() => {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    return d.toISOString().slice(0, 10);
  })();

  if (!plan) return <div className="py-16 text-center text-sm text-zeno-muted">Preparing your adaptive plan…</div>;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Adaptive Daily Learning Engine</p>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">Mission for {plan.plan_date}</h1>
          <p className="text-sm text-zeno-muted mt-1">{plan.adaptation_notes}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={() => generateFor(tomorrowStr)} disabled={busy} className="zeno-btn-secondary">
            <Calendar className="h-4 w-4" /> Preview tomorrow
          </button>
          <button onClick={() => generateFor(selectedDate)} disabled={busy} className="zeno-btn-secondary">
            <RefreshCw className={`h-4 w-4 ${busy ? "animate-spin" : ""}`} /> Adapt plan
          </button>
          <button onClick={() => setShowAdd(!showAdd)} className="zeno-btn-primary">
            <Plus className="h-4 w-4" /> Add task
          </button>
        </div>
      </div>

      {/* Progress Banner */}
      <div className="zeno-card p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="text-sm font-bold">{plan.completed_count} of {plan.total_count} objectives completed ({plan.completion_percent}%)</div>
          <div className="text-xs text-zeno-muted">
            Note: Completing a task does not automatically grant mastery. Use Assessments to verify competency.
          </div>
        </div>
        <div className="w-full sm:w-56 h-2 rounded-full bg-zeno-elevated overflow-hidden">
          <div className="h-full bg-zeno-teal transition-all" style={{ width: `${plan.completion_percent}%` }} />
        </div>
      </div>

      {showAdd && (
        <form onSubmit={addTask} className="zeno-card p-5 space-y-4">
          <h3 className="font-bold text-sm">Add a custom focus task</h3>
          <div className="grid sm:grid-cols-3 gap-3">
            <input className="zeno-input sm:col-span-2" required placeholder="Task title" value={newTask.title} onChange={(e) => setNewTask({ ...newTask, title: e.target.value })} />
            <input className="zeno-input" type="number" min={5} max={240} placeholder="Minutes" value={newTask.estimated_minutes} onChange={(e) => setNewTask({ ...newTask, estimated_minutes: Number(e.target.value) })} />
          </div>
          <div className="grid sm:grid-cols-2 gap-3">
            <input className="zeno-input" placeholder="Subject" value={newTask.subject} onChange={(e) => setNewTask({ ...newTask, subject: e.target.value })} />
            <input className="zeno-input" placeholder="Learning objective" value={newTask.learning_objective} onChange={(e) => setNewTask({ ...newTask, learning_objective: e.target.value })} />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setShowAdd(false)} className="zeno-btn-secondary">Cancel</button>
            <button type="submit" className="zeno-btn-primary">Save task</button>
          </div>
        </form>
      )}

      {/* Task Cards */}
      <div className="space-y-3">
        {plan.tasks.map((t: any) => {
          const isOpen = expanded === t.id;
          return (
            <div key={t.id} className="zeno-card overflow-hidden">
              <div className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="min-w-0 flex-1 cursor-pointer" onClick={() => setExpanded(isOpen ? null : t.id)}>
                  <div className="flex flex-wrap items-center gap-2 mb-1">
                    <span className="rounded-full bg-zeno-accent-soft px-2.5 py-0.5 text-[11px] font-semibold text-zeno-accent">
                      {t.subject}
                    </span>
                    <span className="rounded-full bg-zeno-elevated px-2.5 py-0.5 text-[11px] font-medium text-zeno-muted capitalize">
                      {t.difficulty}
                    </span>
                    {t.adaptation_action && (
                      <span className="rounded-full bg-zeno-amber/15 px-2.5 py-0.5 text-[11px] font-semibold text-zeno-amber">
                        Adapted: {t.adaptation_action.replace(/_/g, " ")}
                      </span>
                    )}
                    <span className="inline-flex items-center gap-1 text-xs text-zeno-muted">
                      <Clock className="h-3 w-3" /> {t.estimated_minutes} min
                    </span>
                  </div>
                  <div className={`text-base font-bold ${t.status === "completed" ? "line-through text-zeno-muted" : ""}`}>
                    {t.title}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <select
                    className="zeno-input py-1.5 text-xs w-40"
                    value={t.status}
                    onChange={(e) => updateTask(t.id, { status: e.target.value })}
                  >
                    {Object.entries(STATUS_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>{v}</option>
                    ))}
                  </select>
                  <button
                    onClick={() => setExpanded(isOpen ? null : t.id)}
                    className="p-2 rounded-lg border border-zeno-border text-zeno-muted hover:text-zeno-ink"
                    aria-label="Toggle task details"
                  >
                    {isOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              {isOpen && (
                <div className="border-t border-zeno-border bg-zeno-elevated/40 p-5 space-y-4 text-sm">
                  <div className="grid sm:grid-cols-2 gap-4">
                    <div>
                      <div className="zeno-label">Learning objective</div>
                      <p className="text-zeno-ink">{t.learning_objective}</p>
                    </div>
                    <div>
                      <div className="zeno-label">Why it matters</div>
                      <p className="text-zeno-muted">{t.why_it_matters}</p>
                    </div>
                  </div>
                  <div className="grid sm:grid-cols-2 gap-4">
                    <div>
                      <div className="zeno-label">Expected outcome</div>
                      <p className="text-zeno-muted text-xs">{t.expected_outcome}</p>
                    </div>
                    <div>
                      <div className="zeno-label">Assessment criteria</div>
                      <p className="text-zeno-muted text-xs">{t.assessment_criteria}</p>
                    </div>
                  </div>
                  {t.checklist?.length > 0 && (
                    <div>
                      <div className="zeno-label">Checklist</div>
                      <div className="space-y-1.5">
                        {t.checklist.map((item: any, idx: number) => (
                          <label key={idx} className="flex items-center gap-2 text-xs cursor-pointer">
                            <input
                              type="checkbox"
                              checked={Boolean(item.done)}
                              onChange={() => {
                                const updated = t.checklist.map((c: any, i: number) => (i === idx ? { ...c, done: !c.done } : c));
                                updateTask(t.id, { status: t.status, checklist: updated });
                              }}
                            />
                            <span className={item.done ? "line-through text-zeno-muted" : ""}>{item.text}</span>
                          </label>
                        ))}
                      </div>
                    </div>
                  )}
                  {t.resources?.length > 0 && (
                    <div>
                      <div className="zeno-label">Verified resources</div>
                      <div className="flex flex-wrap gap-2">
                        {t.resources.map((r: any, idx: number) => (
                          <a key={idx} href={r.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-lg border border-zeno-border bg-zeno-surface px-3 py-1.5 text-xs font-medium text-zeno-accent hover:underline">
                            {r.title} <ExternalLink className="h-3 w-3" />
                          </a>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
