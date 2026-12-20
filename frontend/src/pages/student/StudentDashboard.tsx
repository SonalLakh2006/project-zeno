import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertCircle, ArrowRight, CheckCircle2, Clock, Compass, Flame, Sparkles, TrendingUp } from "lucide-react";
import { apiRequest } from "../../api/client";
import { useAuth } from "../../contexts/AuthContext";

export function StudentDashboard() {
  const { user } = useAuth();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = async () => {
    try {
      const res = await apiRequest("/planner/dashboard");
      setData(res);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const respondRec = async (id: string, decision: "accepted" | "rejected") => {
    await apiRequest(`/planner/recommendations/${id}/respond`, {
      method: "POST",
      body: JSON.stringify({ decision }),
    });
    load();
  };

  if (loading) return <div className="py-16 text-center text-sm text-zeno-muted">Loading your ZENO workspace…</div>;
  if (error) return <div className="zeno-card p-6 text-zeno-rose text-sm">{error}</div>;

  const plan = data.today_plan;
  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">
            {new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}
          </p>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">
            Welcome back, {user?.full_name.split(" ")[0]}
          </h1>
          <p className="text-sm text-zeno-muted mt-1">
            {data.career_goal ? `Active goal: ${data.career_goal}` : "Set a career goal to unlock prerequisite-aware daily guidance."}
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <Link to="/mentor" className="zeno-btn-secondary">Ask AI Mentor</Link>
          <Link to="/today" className="zeno-btn-primary">Open Today&apos;s Mission <ArrowRight className="h-4 w-4" /></Link>
        </div>
      </div>

      {/* Key Metrics */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="zeno-card p-5">
          <div className="flex items-center justify-between text-zeno-muted text-xs font-semibold uppercase">
            <span>Today&apos;s progress</span>
            <Sparkles className="h-4 w-4 text-zeno-accent" />
          </div>
          <div className="mt-2 text-2xl font-extrabold">{plan.completion_percent}%</div>
          <div className="mt-2 h-1.5 w-full rounded-full bg-zeno-elevated overflow-hidden">
            <div className="h-full bg-zeno-accent rounded-full transition-all" style={{ width: `${plan.completion_percent}%` }} />
          </div>
          <div className="mt-1.5 text-xs text-zeno-muted">{plan.completed_count}/{plan.total_count} tasks · {plan.total_planned_minutes} min</div>
        </div>

        <div className="zeno-card p-5">
          <div className="flex items-center justify-between text-zeno-muted text-xs font-semibold uppercase">
            <span>Active roadmap</span>
            <Compass className="h-4 w-4 text-zeno-teal" />
          </div>
          <div className="mt-2 text-2xl font-extrabold">
            {data.active_roadmap ? `${data.active_roadmap.readiness_score}%` : "—"}
          </div>
          <div className="mt-1.5 text-xs text-zeno-muted truncate">
            {data.active_roadmap ? `${data.active_roadmap.title} readiness` : "No roadmap activated yet"}
          </div>
        </div>

        <div className="zeno-card p-5">
          <div className="flex items-center justify-between text-zeno-muted text-xs font-semibold uppercase">
            <span>Learning streak</span>
            <Flame className="h-4 w-4 text-zeno-amber" />
          </div>
          <div className="mt-2 text-2xl font-extrabold">{data.streak_days}d</div>
          <div className="mt-1.5 text-xs text-zeno-muted">7-day consistency: {data.consistency_score}%</div>
        </div>

        <div className="zeno-card p-5">
          <div className="flex items-center justify-between text-zeno-muted text-xs font-semibold uppercase">
            <span>Assessed gaps</span>
            <TrendingUp className="h-4 w-4 text-zeno-rose" />
          </div>
          <div className="mt-2 text-2xl font-extrabold">{data.weak_skills.length}</div>
          <div className="mt-1.5 text-xs text-zeno-muted">
            {data.weak_skills.length ? "Flagged for remediation" : "Take a diagnostic check"}
          </div>
        </div>
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        {/* Today's Mission preview */}
        <div className="lg:col-span-2 zeno-card p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-lg font-bold">Today&apos;s mission</h2>
              <p className="text-xs text-zeno-muted mt-0.5">{plan.adaptation_notes}</p>
            </div>
            <Link to="/today" className="text-xs font-semibold text-zeno-accent hover:underline shrink-0">View all</Link>
          </div>
          <div className="space-y-2.5">
            {plan.tasks.slice(0, 5).map((t: any) => (
              <div key={t.id} className="flex items-start justify-between gap-3 rounded-xl border border-zeno-border p-3.5 hover:bg-zeno-elevated/50 transition">
                <div className="flex items-start gap-3 min-w-0">
                  <CheckCircle2 className={`h-5 w-5 shrink-0 mt-0.5 ${t.status === "completed" ? "text-zeno-teal" : "text-zeno-border"}`} />
                  <div className="min-w-0">
                    <div className={`text-sm font-semibold ${t.status === "completed" ? "line-through text-zeno-muted" : ""}`}>{t.title}</div>
                    <div className="text-xs text-zeno-muted mt-0.5 line-clamp-1">{t.why_it_matters}</div>
                  </div>
                </div>
                <span className="inline-flex items-center gap-1 rounded-full bg-zeno-elevated px-2.5 py-1 text-[11px] font-medium text-zeno-muted shrink-0">
                  <Clock className="h-3 w-3" /> {t.estimated_minutes}m
                </span>
              </div>
            ))}
          </div>
          {!data.active_roadmap && (
            <div className="rounded-xl border border-zeno-accent/25 bg-zeno-accent-soft p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="text-sm">
                <span className="font-semibold text-zeno-accent">Start with your ambition.</span>
                <span className="text-zeno-muted"> Tell ZENO where you want to go to build your prerequisite-aware roadmap.</span>
              </div>
              <Link to="/roadmap" className="zeno-btn-primary shrink-0">Build roadmap</Link>
            </div>
          )}
        </div>

        {/* Right column: Explainable recommendations + deadlines + news */}
        <div className="space-y-5">
          {data.recommendations.length > 0 && (
            <div className="zeno-card p-5 space-y-3">
              <h2 className="text-sm font-bold flex items-center gap-2">
                <AlertCircle className="h-4 w-4 text-zeno-accent" /> Recommended next actions
              </h2>
              {data.recommendations.map((r: any) => (
                <div key={r.id} className="rounded-xl bg-zeno-elevated/70 p-3.5 space-y-2 text-xs">
                  <div><span className="font-semibold">Observation:</span> {r.observation}</div>
                  <div className="text-zeno-muted"><span className="font-semibold text-zeno-ink">Why it matters:</span> {r.why_it_matters}</div>
                  <div><span className="font-semibold">Action:</span> {r.suggested_action}</div>
                  <div className="flex gap-2 pt-1">
                    <button onClick={() => respondRec(r.id, "accepted")} className="rounded-lg bg-zeno-accent px-2.5 py-1 text-white font-semibold">Accept</button>
                    <button onClick={() => respondRec(r.id, "rejected")} className="rounded-lg border border-zeno-border px-2.5 py-1 text-zeno-muted font-medium">Dismiss</button>
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="zeno-card p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold">Upcoming exams</h2>
              <Link to="/academics" className="text-xs font-semibold text-zeno-accent hover:underline">Manage</Link>
            </div>
            {data.upcoming_exams.length === 0 ? (
              <p className="text-xs text-zeno-muted">No upcoming exam dates logged. Add academic exams so ZENO balances career and exam prep.</p>
            ) : (
              data.upcoming_exams.map((ex: any) => (
                <div key={ex.id} className="flex items-center justify-between text-xs border-b last:border-0 border-zeno-border pb-2 last:pb-0">
                  <span className="font-medium">{ex.name}</span>
                  <span className="text-zeno-amber font-semibold">{ex.exam_date}</span>
                </div>
              ))
            )}
          </div>

          <div className="zeno-card p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold">Opportunity deadlines</h2>
              <Link to="/opportunities" className="text-xs font-semibold text-zeno-accent hover:underline">Explore</Link>
            </div>
            {!data.upcoming_opportunities || data.upcoming_opportunities.length === 0 ? (
              <p className="text-xs text-zeno-muted">Track hackathons, scholarships, exams, or college events to see deadlines here.</p>
            ) : (
              data.upcoming_opportunities.map((op: any) => (
                <div key={op.id} className="flex items-center justify-between text-xs border-b last:border-0 border-zeno-border pb-2 last:pb-0 gap-2">
                  <span className="font-medium truncate">{op.title}</span>
                  <span className="text-zeno-accent font-semibold shrink-0">{op.days_left}d</span>
                </div>
              ))
            )}
          </div>

          <div className="zeno-card p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold">News briefing</h2>
              <Link to="/news" className="text-xs font-semibold text-zeno-accent hover:underline">Open feed</Link>
            </div>
            {data.news_briefing.length === 0 ? (
              <p className="text-xs text-zeno-muted">No articles cached yet. Open News &amp; Intel to fetch verified RSS feeds.</p>
            ) : (
              data.news_briefing.map((n: any) => (
                <a key={n.id} href={n.source_url} target="_blank" rel="noreferrer" className="block group">
                  <div className="text-xs font-semibold group-hover:text-zeno-accent line-clamp-2">{n.headline}</div>
                  <div className="text-[11px] text-zeno-muted">{n.publisher}</div>
                </a>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
