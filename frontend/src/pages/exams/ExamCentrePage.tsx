import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Award, CheckCircle2, Clock, Play, ShieldCheck, Sparkles } from "lucide-react";
import { apiRequest } from "../../api/client";
import { useAuth } from "../../contexts/AuthContext";

export function ExamCentrePage() {
  const { user } = useAuth();
  const navigate = useNavigate();

  const [tab, setTab] = useState<"self" | "teacher" | "diagnostics">("self");
  const [modes, setModes] = useState<any[]>([]);
  const [recs, setRecs] = useState<any>({ recommended: [], mastered_topics: [], weak_topics: [] });
  const [selfExams, setSelfExams] = useState<any[]>([]);
  const [teacherExams, setTeacherExams] = useState<any[]>([]);
  const [diagnostics, setDiagnostics] = useState<any[]>([]);
  const [skills, setSkills] = useState<any[]>([]);

  const [genForm, setGenForm] = useState({
    subject: "",
    topicsText: "",
    difficulty: "moderate_to_difficult",
    exam_format: "mixed",
    mode_label: "standard",
    question_count: 50,
    duration_minutes: "",
    negative_marking: 0,
    security_mode: "practice",
    use_ai: true,
    camera_optional: false,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Quick diagnostic inline state (preserved from existing module)
  const [activeDiag, setActiveDiag] = useState<any>(null);
  const [diagAns, setDiagAns] = useState<Record<string, number>>({});
  const [diagResult, setDiagResult] = useState<any>(null);

  const load = async () => {
    const [m, r, se, te, dg, sk] = await Promise.all([
      apiRequest("/exams/modes"),
      apiRequest("/exams/self/recommendations").catch(() => ({ recommended: [], mastered_topics: [], weak_topics: [] })),
      apiRequest("/exams/self").catch(() => []),
      apiRequest("/exams/available").catch(() => []),
      apiRequest("/assessments").catch(() => []),
      apiRequest("/assessments/skills").catch(() => []),
    ]);
    setModes(m.modes || []);
    setRecs(r);
    setSelfExams(se);
    setTeacherExams(te);
    setDiagnostics(dg);
    setSkills(sk);
  };

  useEffect(() => {
    load();
  }, []);

  const pickMode = (m: any) => {
    setGenForm((prev) => ({
      ...prev,
      mode_label: m.code,
      question_count: m.question_count,
      duration_minutes: String(m.default_minutes),
    }));
  };

  const generateSelfExam = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setNotice("");
    if (!genForm.subject.trim()) {
      setError("Please enter a subject to generate your examination.");
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest("/exams/self/generate", {
        method: "POST",
        body: JSON.stringify({
          subject: genForm.subject.trim(),
          topics: genForm.topicsText.split(",").map((t) => t.trim()).filter(Boolean),
          domain_code: user?.profile?.domain_code || "",
          difficulty: genForm.difficulty,
          exam_format: genForm.exam_format,
          mode_label: genForm.mode_label,
          question_count: Number(genForm.question_count) || 50,
          duration_minutes: genForm.duration_minutes ? Number(genForm.duration_minutes) : null,
          negative_marking: Number(genForm.negative_marking) || 0,
          security_mode: genForm.security_mode,
          use_ai: genForm.use_ai,
          camera_optional: genForm.camera_optional,
        }),
      });
      setNotice(`Ready: ${res.title} (${res.question_source.replace(/_/g, " ")}) — ${res.source_note}`);
      await load();
      navigate(`/exam-centre/self/${res.id}`);
    } catch (err: any) {
      setError(err.message || "Could not generate examination.");
    } finally {
      setBusy(false);
    }
  };

  const launchRecommended = (rec: any) => {
    setGenForm((prev) => ({
      ...prev,
      subject: rec.subject,
      topicsText: (rec.topics || []).join(", "),
      mode_label: rec.mode_label || "practice",
      question_count: rec.question_count || 20,
      difficulty: rec.difficulty || "moderate_to_difficult",
    }));
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">ZENO Computer-Based Testing (CBT) Centre</p>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">My Self-Assessment &amp; Examinations</h1>
        <p className="text-sm text-zeno-muted mt-1">
          Generate personalised 10–100 question CBT mock exams, take scheduled teacher examinations with server-authoritative timers, and track verified skill proficiency.
        </p>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-zeno-border pb-3">
        {[
          { key: "self", label: `My Self-Assessment Centre (${selfExams.length})` },
          { key: "teacher", label: `Scheduled Class Exams (${teacherExams.length})` },
          { key: "diagnostics", label: `Quick Diagnostics (${diagnostics.length})` },
        ].map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key as any)}
            className={tab === t.key ? "zeno-btn-primary py-2 text-xs" : "zeno-btn-secondary py-2 text-xs"}
          >
            {t.label}
          </button>
        ))}
      </div>

      {error && <div className="rounded-xl border border-zeno-rose/30 bg-zeno-rose/10 px-4 py-3 text-xs text-zeno-rose">{error}</div>}
      {notice && <div className="rounded-xl border border-zeno-teal/30 bg-zeno-teal/10 px-4 py-3 text-xs text-zeno-teal">{notice}</div>}

      {/* ================= MY SELF-ASSESSMENT CENTRE ================= */}
      {tab === "self" && (
        <div className="space-y-6">
          {/* Mode Presets */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
            {modes.map((m) => (
              <button
                key={m.code}
                type="button"
                onClick={() => pickMode(m)}
                className={`text-left rounded-2xl border p-4 transition ${
                  genForm.mode_label === m.code
                    ? "border-zeno-accent bg-zeno-accent-soft"
                    : "border-zeno-border bg-zeno-surface hover:border-zeno-accent/40"
                }`}
              >
                <div className="text-xs font-extrabold">{m.label}</div>
                <div className="text-xl font-extrabold text-zeno-accent mt-1">{m.question_count} Qs</div>
                <div className="text-[10px] text-zeno-muted mt-0.5">{m.default_minutes} min · {m.description}</div>
              </button>
            ))}
          </div>

          {/* Exam Generator Form */}
          <form onSubmit={generateSelfExam} className="zeno-card p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="font-bold text-base flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-zeno-accent" /> Create Personalised CBT Examination
              </h2>
              <span className="text-[10px] uppercase font-semibold text-zeno-muted">Domain: {(user?.profile?.domain_code || "general").replace(/_/g, " ")}</span>
            </div>

            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label className="zeno-label">Subject *</label>
                <input
                  className="zeno-input"
                  required
                  placeholder="e.g. Python, Child Development & Pedagogy, Anatomy, Accountancy"
                  value={genForm.subject}
                  onChange={(e) => setGenForm({ ...genForm, subject: e.target.value })}
                />
              </div>
              <div>
                <label className="zeno-label">Specific Topics (comma separated)</label>
                <input
                  className="zeno-input"
                  placeholder="e.g. Loops, Functions, Dictionaries (blank = comprehensive)"
                  value={genForm.topicsText}
                  onChange={(e) => setGenForm({ ...genForm, topicsText: e.target.value })}
                />
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div>
                <label className="zeno-label">Questions</label>
                <input className="zeno-input" type="number" min={5} max={100} value={genForm.question_count} onChange={(e) => setGenForm({ ...genForm, question_count: Number(e.target.value), mode_label: "custom" })} />
              </div>
              <div>
                <label className="zeno-label">Duration (min)</label>
                <input className="zeno-input" type="number" min={5} max={300} placeholder="Auto" value={genForm.duration_minutes} onChange={(e) => setGenForm({ ...genForm, duration_minutes: e.target.value })} />
              </div>
              <div>
                <label className="zeno-label">Difficulty</label>
                <select className="zeno-input" value={genForm.difficulty} onChange={(e) => setGenForm({ ...genForm, difficulty: e.target.value })}>
                  <option value="easy">Easy</option>
                  <option value="medium">Moderate</option>
                  <option value="moderate_to_difficult">Moderate to Difficult</option>
                  <option value="hard">Difficult</option>
                  <option value="mixed">Mixed</option>
                </select>
              </div>
              <div>
                <label className="zeno-label">Format</label>
                <select className="zeno-input" value={genForm.exam_format} onChange={(e) => setGenForm({ ...genForm, exam_format: e.target.value })}>
                  <option value="mixed">Mixed (Recommended)</option>
                  <option value="mcq">MCQ Only</option>
                  <option value="multi_select">Multi-Select</option>
                  <option value="true_false">True / False</option>
                  <option value="numerical">Numerical</option>
                  <option value="coding">Coding</option>
                  <option value="case_study">Case Study</option>
                  <option value="short_answer">Short Answer</option>
                </select>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-5 text-xs pt-1">
              <div className="flex items-center gap-2">
                <span className="font-semibold text-zeno-muted">Security:</span>
                <select className="zeno-input py-1.5 text-xs w-40" value={genForm.security_mode} onChange={(e) => setGenForm({ ...genForm, security_mode: e.target.value })}>
                  <option value="practice">Practice (Relaxed)</option>
                  <option value="strict">Strict CBT (Fullscreen + 3-strike)</option>
                </select>
              </div>
              <label className="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" checked={genForm.use_ai} onChange={(e) => setGenForm({ ...genForm, use_ai: e.target.checked })} />
                Use live AI generation (falls back honestly to verified bank)
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" checked={genForm.camera_optional} onChange={(e) => setGenForm({ ...genForm, camera_optional: e.target.checked })} />
                Enable optional webcam preview
              </label>
            </div>

            <button type="submit" disabled={busy} className="zeno-btn-primary w-full py-3">
              {busy ? "Generating & validating questions…" : `Generate & Open ${genForm.question_count}-Question CBT Exam`}
            </button>
          </form>

          {/* Progress-Based Recommendations */}
          {recs.recommended?.length > 0 && (
            <div className="space-y-3">
              <h2 className="font-bold text-sm">Recommended Based on Your Progress</h2>
              <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {recs.recommended.map((r: any, idx: number) => (
                  <div key={idx} className="zeno-card p-4 flex flex-col justify-between gap-3 text-xs">
                    <div>
                      <span className="rounded bg-zeno-accent-soft px-2 py-0.5 text-[10px] font-bold uppercase text-zeno-accent">{r.kind.replace(/_/g, " ")}</span>
                      <div className="font-bold text-sm mt-1.5">{r.subject} ({r.question_count} Qs)</div>
                      <p className="text-zeno-muted mt-1">{r.reason}</p>
                    </div>
                    <button onClick={() => launchRecommended(r)} className="zeno-btn-secondary py-1.5 text-xs">Load into Generator</button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Previous Self-Assessments */}
          <div className="zeno-card p-5 space-y-3">
            <h2 className="font-bold text-sm">Your Self-Assessment History</h2>
            {selfExams.length === 0 ? (
              <p className="text-xs text-zeno-muted">No self-assessments created yet. Pick a mode preset above to start.</p>
            ) : (
              <div className="space-y-2">
                {selfExams.map((e) => (
                  <div key={e.id} className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 rounded-xl border border-zeno-border p-3.5 text-xs">
                    <div>
                      <div className="font-bold text-sm">{e.title}</div>
                      <div className="text-zeno-muted">{e.subject} · {e.question_count} Qs · {e.duration_minutes} min · Source: {e.question_source.replace(/_/g, " ")}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      {e.latest_status && (
                        <span className="rounded-full bg-zeno-teal/15 px-2.5 py-1 text-[10px] font-bold text-zeno-teal">
                          {e.latest_status.replace(/_/g, " ")} {e.latest_percentage !== null ? `(${e.latest_percentage}%)` : ""}
                        </span>
                      )}
                      <button onClick={() => navigate(`/exam-centre/self/${e.id}`)} className="zeno-btn-primary py-1.5 px-3 text-xs">
                        <Play className="h-3 w-3" /> {e.latest_status === "in_progress" ? "Resume" : e.latest_status ? "Retake" : "Start"}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ================= SCHEDULED CLASS EXAMS ================= */}
      {tab === "teacher" && (
        <div className="grid sm:grid-cols-2 gap-4">
          {teacherExams.length === 0 ? (
            <div className="zeno-card p-8 text-center text-xs text-zeno-muted sm:col-span-2">
              No scheduled classroom examinations yet. Join a teacher&apos;s classroom in Academics to access institutional CBT exams.
            </div>
          ) : (
            teacherExams.map((ex) => (
              <div key={ex.id} className="zeno-card p-5 flex flex-col justify-between gap-4">
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-[10px]">
                    <span className="rounded bg-zeno-accent-soft px-2 py-0.5 font-bold uppercase text-zeno-accent">{ex.subject}</span>
                    <span className="inline-flex items-center gap-1 text-zeno-muted"><ShieldCheck className="h-3 w-3" /> Monitored CBT</span>
                  </div>
                  <h3 className="font-bold text-base">{ex.title}</h3>
                  <div className="flex flex-wrap gap-3 text-xs text-zeno-muted">
                    <span>{ex.question_count} questions</span>
                    <span className="inline-flex items-center gap-1"><Clock className="h-3 w-3" /> {ex.duration_minutes} min</span>
                    <span>{ex.total_marks} marks</span>
                  </div>
                  {ex.my_attempt_status && (
                    <div className="text-xs font-semibold text-zeno-teal pt-1">
                      Attempt: {ex.my_attempt_status.replace(/_/g, " ")} {ex.my_percentage !== null ? `· ${ex.my_percentage}%` : ""}
                    </div>
                  )}
                </div>
                <button onClick={() => navigate(`/exam-centre/teacher/${ex.id}`)} className="zeno-btn-primary w-full py-2 text-xs">
                  {ex.my_attempt_status === "in_progress" ? "Resume Examination" : ex.my_attempt_status ? "View Result" : "Enter Examination Centre"}
                </button>
              </div>
            ))
          )}
        </div>
      )}

      {/* ================= LEGACY QUICK DIAGNOSTICS ================= */}
      {tab === "diagnostics" && (
        <div className="space-y-6">
          {skills.length > 0 && (
            <div className="zeno-card p-5 space-y-3">
              <h2 className="font-bold text-sm flex items-center gap-2"><Award className="h-4 w-4 text-zeno-teal" /> Assessed Skill Proficiency</h2>
              <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {skills.map((s) => (
                  <div key={s.competency_code} className="rounded-xl border border-zeno-border p-3.5 space-y-2">
                    <div className="flex justify-between text-xs font-bold">
                      <span>{s.competency_name}</span>
                      <span className={s.proficiency_score < 60 ? "text-zeno-rose" : "text-zeno-teal"}>{Math.round(s.proficiency_score)}%</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-zeno-elevated overflow-hidden">
                      <div className={`h-full rounded-full ${s.proficiency_score < 60 ? "bg-zeno-rose" : "bg-zeno-teal"}`} style={{ width: `${s.proficiency_score}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {activeDiag ? (
            <div className="zeno-card p-6 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="font-bold text-lg">{activeDiag.title}</h2>
                <button onClick={() => { setActiveDiag(null); setDiagResult(null); setDiagAns({}); }} className="zeno-btn-secondary py-1.5 text-xs">Back</button>
              </div>
              {diagResult ? (
                <div className="rounded-xl bg-zeno-teal/15 text-zeno-teal p-4 text-sm font-semibold">
                  <CheckCircle2 className="h-4 w-4 inline mr-1" /> Score: {diagResult.score_percent}% ({diagResult.correct_count}/{diagResult.total_questions}) — {diagResult.feedback}
                </div>
              ) : (
                <div className="space-y-4">
                  {activeDiag.questions.map((q: any, idx: number) => (
                    <div key={q.id} className="space-y-2">
                      <div className="font-semibold text-sm">{idx + 1}. {q.prompt}</div>
                      <div className="grid sm:grid-cols-2 gap-2">
                        {q.options.map((opt: string, oi: number) => (
                          <button
                            key={oi}
                            onClick={() => setDiagAns({ ...diagAns, [q.id]: oi })}
                            className={`text-left rounded-xl border px-3 py-2 text-xs ${diagAns[q.id] === oi ? "border-zeno-accent bg-zeno-accent-soft font-semibold" : "border-zeno-border"}`}
                          >
                            {opt}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                  <button
                    onClick={async () => {
                      const res = await apiRequest(`/assessments/${activeDiag.id}/attempt`, { method: "POST", body: JSON.stringify({ answers: diagAns }) });
                      setDiagResult(res);
                      load();
                    }}
                    className="zeno-btn-primary"
                  >
                    Submit Check
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {diagnostics.map((a) => (
                <div key={a.id} className="zeno-card p-5 flex flex-col justify-between gap-4">
                  <div>
                    <span className="rounded bg-zeno-elevated px-2 py-0.5 text-[10px] font-bold uppercase text-zeno-muted">{a.domain_code.replace(/_/g, " ")}</span>
                    <h3 className="font-bold text-base mt-2">{a.title}</h3>
                    <p className="text-xs text-zeno-muted mt-1">{a.description}</p>
                  </div>
                  <button onClick={() => { setActiveDiag(a); setDiagAns({}); setDiagResult(null); }} className="zeno-btn-secondary w-full py-2 text-xs">
                    Start ({a.questions.length} Qs)
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
