import React, { useEffect, useState } from "react";
import { Award, CheckCircle2, Download, ExternalLink, FileUp, RefreshCw, Shield, Trash2 } from "lucide-react";
import { apiRequest, downloadWithAuth } from "../../api/client";
import { useAuth } from "../../contexts/AuthContext";

/* ================= ACADEMICS & DOCUMENTS ================= */
export function AcademicsPage() {
  const [subjects, setSubjects] = useState<any[]>([]);
  const [records, setRecords] = useState<any[]>([]);
  const [docs, setDocs] = useState<any[]>([]);
  const [classes, setClasses] = useState<any[]>([]);
  const [subjForm, setSubjForm] = useState({ name: "", exam_date: "", target_score: "" });
  const [recForm, setRecForm] = useState({ subject_name: "", title: "", score: "", max_score: "100" });
  const [joinCode, setJoinCode] = useState("");
  const [docType, setDocType] = useState("marksheet");
  const [msg, setMsg] = useState("");

  const load = async () => {
    const [s, r, d, c] = await Promise.all([
      apiRequest("/academics/subjects"),
      apiRequest("/academics/records"),
      apiRequest("/academics/documents"),
      apiRequest("/teacher/classrooms"),
    ]);
    setSubjects(s);
    setRecords(r);
    setDocs(d);
    setClasses(c);
  };

  useEffect(() => {
    load();
  }, []);

  const addSubject = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiRequest("/academics/subjects", {
      method: "POST",
      body: JSON.stringify({ name: subjForm.name, exam_date: subjForm.exam_date || null, target_score: subjForm.target_score }),
    });
    setSubjForm({ name: "", exam_date: "", target_score: "" });
    load();
  };

  const addRecord = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiRequest("/academics/records", {
      method: "POST",
      body: JSON.stringify({
        subject_name: recForm.subject_name,
        title: recForm.title,
        score: recForm.score ? Number(recForm.score) : null,
        max_score: recForm.max_score ? Number(recForm.max_score) : null,
      }),
    });
    setRecForm({ subject_name: "", title: "", score: "", max_score: "100" });
    load();
  };

  const joinClass = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/teacher/classrooms/join", { method: "POST", body: JSON.stringify({ invite_code: joinCode }) });
      setMsg(`Joined ${res.name} (${res.subject})`);
      setJoinCode("");
      load();
    } catch (err: any) {
      setMsg(err.message);
    }
  };

  const uploadDoc = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("doc_type", docType);
    fd.append("file", file);
    const res = await apiRequest("/academics/documents/upload", { method: "POST", body: fd });
    setMsg(`Uploaded ${res.original_filename} (${res.extraction_status}). Verify before committing.`);
    load();
  };

  const verifyDoc = async (d: any, approve: boolean) => {
    const first = d.extracted_fields?.detected_subject_scores?.[0];
    await apiRequest(`/academics/documents/${d.id}/verify`, {
      method: "POST",
      body: JSON.stringify({
        approve,
        subject_name: first?.subject || d.original_filename,
        title: `Document: ${d.original_filename}`,
        score: first?.score ?? null,
        max_score: first?.max_score ?? null,
      }),
    });
    load();
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Academic Records &amp; Document Verification</p>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">Academics &amp; Documents</h1>
      </div>
      {msg && <div className="rounded-xl border border-zeno-accent/30 bg-zeno-accent-soft px-4 py-2.5 text-xs text-zeno-accent font-medium">{msg}</div>}

      <div className="grid lg:grid-cols-2 gap-6">
        <div className="zeno-card p-5 space-y-4">
          <h2 className="font-bold text-sm">Subjects &amp; Exam Dates (Feeds Daily Planner)</h2>
          <form onSubmit={addSubject} className="grid sm:grid-cols-3 gap-2">
            <input className="zeno-input" required placeholder="Subject name" value={subjForm.name} onChange={(e) => setSubjForm({ ...subjForm, name: e.target.value })} />
            <input className="zeno-input" type="date" value={subjForm.exam_date} onChange={(e) => setSubjForm({ ...subjForm, exam_date: e.target.value })} />
            <button className="zeno-btn-primary" type="submit">Add subject</button>
          </form>
          <div className="space-y-2">
            {subjects.map((s) => (
              <div key={s.id} className="flex items-center justify-between text-sm border-b border-zeno-border pb-2">
                <div>
                  <span className="font-semibold">{s.name}</span>
                  {s.exam_date && <span className="ml-2 text-xs text-zeno-amber font-medium">Exam: {s.exam_date}</span>}
                </div>
                <button onClick={async () => { await apiRequest(`/academics/subjects/${s.id}`, { method: "DELETE" }); load(); }} className="text-zeno-muted hover:text-zeno-rose" aria-label="Delete subject">
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
          </div>
        </div>

        <div className="zeno-card p-5 space-y-4">
          <h2 className="font-bold text-sm">Enrolled Classrooms</h2>
          <form onSubmit={joinClass} className="flex gap-2">
            <input className="zeno-input" required placeholder="Enter teacher invite code (e.g. ZN-A1B2C3)" value={joinCode} onChange={(e) => setJoinCode(e.target.value)} />
            <button className="zeno-btn-primary shrink-0" type="submit">Join</button>
          </form>
          <div className="space-y-2">
            {classes.length === 0 && <p className="text-xs text-zeno-muted">Not enrolled in any teacher classrooms yet.</p>}
            {classes.map((c) => (
              <div key={c.id} className="rounded-xl border border-zeno-border p-3 text-sm">
                <div className="font-semibold">{c.name}</div>
                <div className="text-xs text-zeno-muted">{c.subject} · {c.grade_or_semester}</div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Document Upload & Verification */}
      <div className="zeno-card p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="font-bold text-sm">Upload Marksheets, Syllabi &amp; Certificates</h2>
            <p className="text-xs text-zeno-muted">Extracted fields always require your verification before entering academic records.</p>
          </div>
          <div className="flex items-center gap-2">
            <select className="zeno-input py-1.5 text-xs w-36" value={docType} onChange={(e) => setDocType(e.target.value)}>
              <option value="marksheet">Marksheet</option>
              <option value="syllabus">Syllabus</option>
              <option value="certificate">Certificate</option>
              <option value="assignment">Assignment</option>
            </select>
            <label className="zeno-btn-primary cursor-pointer py-2 text-xs">
              <FileUp className="h-4 w-4" /> Upload file
              <input type="file" className="hidden" onChange={uploadDoc} accept=".pdf,.txt,.md,.csv,.json,.docx,.pptx,.png,.jpg,.jpeg" />
            </label>
          </div>
        </div>
        <div className="space-y-2">
          {docs.map((d) => (
            <div key={d.id} className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-xl border border-zeno-border p-3 text-xs">
              <div>
                <div className="font-semibold">{d.original_filename} <span className="ml-1 uppercase text-[10px] text-zeno-muted">({d.doc_type})</span></div>
                <div className="text-zeno-muted">Extraction: {d.extraction_status} · Verification: {d.verification_status}</div>
              </div>
              {d.verification_status === "pending_verification" && (
                <div className="flex gap-2">
                  <button onClick={() => verifyDoc(d, true)} className="rounded-lg bg-zeno-teal px-3 py-1.5 text-white font-semibold">Confirm &amp; Verify</button>
                  <button onClick={() => verifyDoc(d, false)} className="rounded-lg border border-zeno-border px-3 py-1.5 text-zeno-muted">Reject</button>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Academic Records */}
      <div className="zeno-card p-5 space-y-4">
        <h2 className="font-bold text-sm">Academic Marks &amp; Records (Provenance-Tagged)</h2>
        <form onSubmit={addRecord} className="grid sm:grid-cols-5 gap-2">
          <input className="zeno-input" required placeholder="Subject" value={recForm.subject_name} onChange={(e) => setRecForm({ ...recForm, subject_name: e.target.value })} />
          <input className="zeno-input sm:col-span-2" required placeholder="Title (e.g. Midterm)" value={recForm.title} onChange={(e) => setRecForm({ ...recForm, title: e.target.value })} />
          <input className="zeno-input" type="number" placeholder="Score" value={recForm.score} onChange={(e) => setRecForm({ ...recForm, score: e.target.value })} />
          <button className="zeno-btn-primary" type="submit">Log mark</button>
        </form>
        <div className="space-y-2">
          {records.map((r) => (
            <div key={r.id} className="flex items-center justify-between text-xs border-b border-zeno-border pb-2">
              <div>
                <span className="font-semibold text-sm">{r.title}</span>
                <span className="ml-2 text-zeno-muted">{r.subject_name}</span>
                <span className={`ml-2 rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${r.provenance === "teacher_submitted" ? "bg-zeno-teal/15 text-zeno-teal" : "bg-zeno-elevated text-zeno-muted"}`}>
                  {r.provenance.replace(/_/g, " ")}
                </span>
              </div>
              <div className="font-semibold">{r.score !== null ? `${r.score}/${r.max_score || 100}` : "—"}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ================= ASSESSMENTS & SKILL INTELLIGENCE ================= */
export function AssessmentsPage() {
  const [assessments, setAssessments] = useState<any[]>([]);
  const [skills, setSkills] = useState<any[]>([]);
  const [exams, setExams] = useState<any[]>([]);
  const [active, setActive] = useState<any>(null);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [result, setResult] = useState<any>(null);

  // Timed Exam state
  const [activeExam, setActiveExam] = useState<any>(null);
  const [examAnswers, setExamAnswers] = useState<Record<string, any>>({});
  const [remainingSec, setRemainingSec] = useState<number>(0);
  const [examWarning, setExamWarning] = useState("");
  const [examResult, setExamResult] = useState<any>(null);

  const load = async () => {
    const [a, s, ex] = await Promise.all([
      apiRequest("/assessments"),
      apiRequest("/assessments/skills"),
      apiRequest("/exams/available").catch(() => []),
    ]);
    setAssessments(a);
    setSkills(s);
    setExams(ex);
  };

  useEffect(() => {
    load();
  }, []);

  // Countdown timer synced strictly against server expires_at
  useEffect(() => {
    if (!activeExam || activeExam.status !== "in_progress") return;
    const id = window.setInterval(() => {
      const diff = Math.max(0, Math.floor((new Date(activeExam.expires_at).getTime() - Date.now()) / 1000));
      setRemainingSec(diff);
      if (diff === 0) {
        window.clearInterval(id);
        submitTimedExam();
      }
    }, 1000);
    return () => window.clearInterval(id);
  }, [activeExam?.attempt_id, activeExam?.status]);

  // Basic browser integrity telemetry (honest: cannot prevent external devices)
  useEffect(() => {
    if (!activeExam || activeExam.status !== "in_progress") return;
    const reportEvent = async (event_type: string) => {
      try {
        const res = await apiRequest(`/exams/attempts/${activeExam.attempt_id}/integrity`, {
          method: "POST",
          body: JSON.stringify({ event_type, details: document.visibilityState }),
        });
        setExamWarning(`Integrity event logged (${res.violation_count}/${res.max_violations}) — ${res.policy_action.replace(/_/g, " ")}`);
        if (res.policy_action === "auto_submitted") {
          submitTimedExam();
        }
      } catch {
        /* ignore */
      }
    };
    const onVis = () => { if (document.hidden) reportEvent("tab_hidden"); };
    const onBlur = () => reportEvent("window_blur");
    const onFs = () => { if (!document.fullscreenElement) reportEvent("fullscreen_exit"); };
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("blur", onBlur);
    document.addEventListener("fullscreenchange", onFs);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("fullscreenchange", onFs);
    };
  }, [activeExam?.attempt_id, activeExam?.status]);

  const startTimedExam = async (ex: any) => {
    if (!window.confirm(`Start "${ex.title}" (${ex.duration_minutes} min, ${ex.question_count} questions)?\n\nBasic browser tab-switch & fullscreen telemetry is logged. This does not prevent external devices. Your timer is server-authoritative and cannot be reset by refreshing.`)) {
      return;
    }
    try {
      await document.documentElement.requestFullscreen?.().catch(() => {});
      const att = await apiRequest(`/exams/${ex.id}/start`, { method: "POST", body: JSON.stringify({ acknowledged_integrity: true }) });
      if (att.status !== "in_progress") {
        setExamResult(att);
        setActiveExam(null);
      } else {
        setActiveExam(att);
        setExamAnswers(att.answers || {});
        setRemainingSec(att.remaining_seconds || 0);
        setExamWarning("");
        setExamResult(null);
      }
    } catch (e: any) {
      setExamWarning(e.message);
    }
  };

  const setTimedAnswer = async (qid: string, val: any) => {
    const next = { ...examAnswers, [qid]: val };
    setExamAnswers(next);
    if (activeExam) {
      await apiRequest(`/exams/attempts/${activeExam.attempt_id}/answers`, {
        method: "PATCH",
        body: JSON.stringify({ answers: { [qid]: val } }),
      }).catch(() => {});
    }
  };

  const submitTimedExam = async () => {
    if (!activeExam) return;
    const res = await apiRequest(`/exams/attempts/${activeExam.attempt_id}/submit`, { method: "POST" });
    setExamResult(res);
    setActiveExam(null);
    if (document.fullscreenElement) await document.exitFullscreen?.().catch(() => {});
    load();
  };

  const fmtTime = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;

  const submit = async () => {
    const res = await apiRequest(`/assessments/${active.id}/attempt`, {
      method: "POST",
      body: JSON.stringify({ answers }),
    });
    setResult(res);
    load();
  };

  if (activeExam) {
    return (
      <div className="space-y-5">
        <div className="zeno-card p-5 flex flex-wrap items-center justify-between gap-3 sticky top-4 z-20 border-zeno-accent/50">
          <div>
            <div className="text-[11px] font-bold uppercase text-zeno-accent">Timed Examination · Autosave Active</div>
            <h1 className="text-xl font-extrabold">{activeExam.title}</h1>
          </div>
          <div className="flex items-center gap-3">
            <div className={`rounded-xl px-4 py-2 font-mono text-lg font-extrabold ${remainingSec < 300 ? "bg-zeno-rose/15 text-zeno-rose" : "bg-zeno-accent-soft text-zeno-accent"}`}>
              {fmtTime(remainingSec)}
            </div>
            <button onClick={submitTimedExam} className="zeno-btn-primary">Submit Exam</button>
          </div>
        </div>
        {examWarning && <div className="rounded-xl border border-zeno-amber/40 bg-zeno-amber/10 px-4 py-2.5 text-xs font-semibold text-zeno-amber">{examWarning}</div>}
        <div className="space-y-4">
          {activeExam.questions.map((q: any, idx: number) => (
            <div key={q.id} className="zeno-card p-5 space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div className="font-semibold text-sm">{idx + 1}. {q.prompt}</div>
                <span className="text-[10px] uppercase text-zeno-muted shrink-0">{q.marks}m · {q.difficulty}</span>
              </div>
              {q.options?.length > 0 ? (
                <div className="grid sm:grid-cols-2 gap-2">
                  {q.options.map((opt: string, oi: number) => (
                    <button
                      key={oi}
                      type="button"
                      onClick={() => setTimedAnswer(q.id, oi)}
                      className={`text-left rounded-xl border px-3.5 py-2.5 text-xs transition ${
                        String(examAnswers[q.id]) === String(oi) ? "border-zeno-accent bg-zeno-accent-soft text-zeno-accent font-semibold" : "border-zeno-border hover:bg-zeno-elevated"
                      }`}
                    >
                      {opt}
                    </button>
                  ))}
                </div>
              ) : (
                <textarea className="zeno-input min-h-[70px] text-xs" placeholder="Enter your answer…" value={examAnswers[q.id] ?? ""} onChange={(e) => setTimedAnswer(q.id, e.target.value)} />
              )}
            </div>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Evidence-Backed Competency &amp; Timed Exams</p>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">Assessments &amp; Skill Intelligence</h1>
        <p className="text-sm text-zeno-muted mt-1">Proficiency updates strictly from demonstrated performance. Low scores automatically flag remediation in Today&apos;s Mission.</p>
      </div>

      {examResult && (
        <div className="zeno-card border-zeno-teal/40 p-5 space-y-2 text-sm">
          <div className="font-bold text-zeno-teal">Exam Submitted ({examResult.status}) — Score: {examResult.score} ({examResult.percentage}%)</div>
          <div className="text-xs text-zeno-muted">Correct: {examResult.correct_count} · Incorrect: {examResult.incorrect_count} · Unanswered: {examResult.unanswered_count} · Integrity events: {examResult.violation_count}</div>
          {examResult.analytics?.recommendations?.length > 0 && (
            <div className="text-xs">{examResult.analytics.recommendations.join(" ")}</div>
          )}
        </div>
      )}

      {exams.length > 0 && (
        <div className="zeno-card p-5 space-y-3">
          <h2 className="font-bold text-sm">Scheduled Classroom Timed Examinations</h2>
          <div className="grid sm:grid-cols-2 gap-3">
            {exams.map((ex) => (
              <div key={ex.id} className="rounded-xl border border-zeno-border p-4 flex flex-col justify-between gap-3 text-xs">
                <div>
                  <div className="font-bold text-sm">{ex.title}</div>
                  <div className="text-zeno-muted">{ex.subject} · {ex.question_count} Qs · {ex.duration_minutes} min · {ex.total_marks} marks</div>
                  {ex.my_attempt_status && <div className="mt-1 font-semibold text-zeno-teal">Status: {ex.my_attempt_status} {ex.my_percentage !== null ? `(${ex.my_percentage}%)` : ""}</div>}
                </div>
                <button onClick={() => startTimedExam(ex)} className="zeno-btn-primary py-1.5 text-xs">
                  {ex.my_attempt_status === "in_progress" ? "Resume Timed Exam" : ex.my_attempt_status ? "View Result" : "Start Timed Exam"}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Proficiency ledger */}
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
                <div className="text-[11px] text-zeno-muted capitalize">{s.level} · {s.evidence_count} attempt(s)</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {active ? (
        <div className="zeno-card p-6 space-y-5">
          <div className="flex items-center justify-between">
            <h2 className="text-xl font-bold">{active.title}</h2>
            <button onClick={() => { setActive(null); setResult(null); setAnswers({}); }} className="zeno-btn-secondary py-1.5 text-xs">Back to list</button>
          </div>
          {result ? (
            <div className="space-y-4">
              <div className={`rounded-xl p-4 text-sm font-semibold ${result.score_percent >= 70 ? "bg-zeno-teal/15 text-zeno-teal" : "bg-zeno-rose/10 text-zeno-rose"}`}>
                Score: {result.score_percent}% ({result.correct_count}/{result.total_questions}) · Level: {result.level} — {result.feedback}
              </div>
              {result.breakdown.map((b: any, idx: number) => (
                <div key={b.question_id} className="rounded-xl border border-zeno-border p-3 text-xs space-y-1">
                  <div className="font-bold">Q{idx + 1}: {b.correct ? "Correct" : "Incorrect"}</div>
                  <div className="text-zeno-muted">{b.explanation}</div>
                </div>
              ))}
            </div>
          ) : (
            <div className="space-y-5">
              {active.questions.map((q: any, idx: number) => (
                <div key={q.id} className="space-y-2">
                  <div className="font-semibold text-sm">{idx + 1}. {q.prompt}</div>
                  <div className="grid sm:grid-cols-2 gap-2">
                    {q.options.map((opt: string, oi: number) => (
                      <button
                        key={oi}
                        type="button"
                        onClick={() => setAnswers({ ...answers, [q.id]: oi })}
                        className={`text-left rounded-xl border px-3.5 py-2.5 text-xs transition ${
                          answers[q.id] === oi ? "border-zeno-accent bg-zeno-accent-soft text-zeno-accent font-semibold" : "border-zeno-border hover:bg-zeno-elevated"
                        }`}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
              <button onClick={submit} className="zeno-btn-primary">Submit &amp; evaluate</button>
            </div>
          )}
        </div>
      ) : (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {assessments.map((a) => (
            <div key={a.id} className="zeno-card p-5 flex flex-col justify-between gap-4">
              <div>
                <span className="rounded-full bg-zeno-elevated px-2.5 py-0.5 text-[10px] font-bold uppercase text-zeno-muted">
                  {a.assessment_type} · {a.difficulty}
                </span>
                <h3 className="font-bold text-base mt-2">{a.title}</h3>
                <p className="text-xs text-zeno-muted mt-1">{a.description}</p>
              </div>
              <button onClick={() => { setActive(a); setAnswers({}); setResult(null); }} className="zeno-btn-primary w-full py-2 text-xs">
                Start check ({a.questions.length} Qs)
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ================= PORTFOLIO & RESUME ================= */
export function PortfolioPage() {
  const [items, setItems] = useState<any[]>([]);
  const [resumes, setResumes] = useState<any[]>([]);
  const [form, setForm] = useState({ item_type: "project", title: "", organization: "", description: "", skills: "", url: "" });
  const [resTitle, setResTitle] = useState("Primary ATS Resume");
  const [template, setTemplate] = useState("ats_one_page");
  const [summary, setSummary] = useState("");
  const [syncMsg, setSyncMsg] = useState("");

  const load = async () => {
    const [it, rs] = await Promise.all([apiRequest("/portfolio/items"), apiRequest("/portfolio/resumes")]);
    setItems(it);
    setResumes(rs);
  };

  useEffect(() => {
    load();
  }, []);

  const syncVerified = async () => {
    const res = await apiRequest("/portfolio/sync-verified", { method: "POST" });
    setSyncMsg(`Synced ${res.added_count} new verified achievement(s) from assessments & teacher grades.`);
    load();
  };

  const addItem = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiRequest("/portfolio/items", {
      method: "POST",
      body: JSON.stringify({ ...form, skills: form.skills.split(",").map((s) => s.trim()).filter(Boolean) }),
    });
    setForm({ item_type: "project", title: "", organization: "", description: "", skills: "", url: "" });
    load();
  };

  const genResume = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiRequest("/portfolio/resumes/generate", {
      method: "POST",
      body: JSON.stringify({ title: resTitle, template, summary, included_item_ids: items.map((i) => i.id), approve: true }),
    });
    load();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Verified Achievements &amp; Export</p>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">Portfolio &amp; Resume Generator</h1>
          <p className="text-sm text-zeno-muted mt-1">Synthesizes ATS-friendly resumes strictly from your real database records with provenance labels.</p>
        </div>
        <button onClick={syncVerified} className="zeno-btn-secondary shrink-0">
          <RefreshCw className="h-4 w-4" /> Sync verified achievements
        </button>
      </div>
      {syncMsg && <div className="rounded-xl border border-zeno-teal/30 bg-zeno-teal/10 px-4 py-2 text-xs text-zeno-teal font-medium">{syncMsg}</div>}

      <div className="grid lg:grid-cols-2 gap-6">
        <form onSubmit={addItem} className="zeno-card p-5 space-y-3">
          <h2 className="font-bold text-sm">Add Portfolio Item</h2>
          <div className="grid sm:grid-cols-2 gap-2">
            <select className="zeno-input" value={form.item_type} onChange={(e) => setForm({ ...form, item_type: e.target.value })}>
              <option value="project">Project</option>
              <option value="certification">Certification</option>
              <option value="achievement">Achievement</option>
              <option value="internship">Internship</option>
              <option value="competition">Competition</option>
              <option value="publication">Publication</option>
              <option value="volunteer">Volunteer</option>
              <option value="leadership">Leadership</option>
            </select>
            <input className="zeno-input" required placeholder="Title *" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          </div>
          <input className="zeno-input" placeholder="Organization / Context" value={form.organization} onChange={(e) => setForm({ ...form, organization: e.target.value })} />
          <textarea className="zeno-input min-h-[72px]" placeholder="Measurable description / outcomes" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          <div className="grid sm:grid-cols-2 gap-2">
            <input className="zeno-input" placeholder="Skills (comma separated)" value={form.skills} onChange={(e) => setForm({ ...form, skills: e.target.value })} />
            <input className="zeno-input" placeholder="Link / GitHub URL" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} />
          </div>
          <button type="submit" className="zeno-btn-primary w-full">Save to portfolio</button>
        </form>

        <form onSubmit={genResume} className="zeno-card p-5 space-y-3">
          <h2 className="font-bold text-sm">Generate New Resume Version</h2>
          <div className="grid sm:grid-cols-2 gap-2">
            <input className="zeno-input" required value={resTitle} onChange={(e) => setResTitle(e.target.value)} placeholder="Resume title *" />
            <select className="zeno-input" value={template} onChange={(e) => setTemplate(e.target.value)}>
              <option value="ats_one_page">ATS One-Page</option>
              <option value="technical">Technical / Engineering</option>
              <option value="teaching">Teaching / Educator CV</option>
              <option value="academic">Academic CV</option>
              <option value="research">Research CV</option>
              <option value="management">Management / MBA</option>
              <option value="internship">Internship Focus</option>
              <option value="international">International Format</option>
            </select>
          </div>
          <textarea className="zeno-input min-h-[96px]" value={summary} onChange={(e) => setSummary(e.target.value)} placeholder="Optional concise professional summary" />
          <button type="submit" className="zeno-btn-primary w-full">Generate &amp; approve snapshot</button>
          <div className="space-y-2 pt-2">
            {resumes.map((r) => (
              <div key={r.id} className="rounded-xl border border-zeno-border p-3 space-y-2">
                <div className="text-sm font-semibold">{r.title} <span className="ml-1 text-[10px] uppercase text-zeno-muted">({r.template.replace(/_/g, " ")})</span></div>
                <div className="flex flex-wrap gap-2">
                  <button type="button" onClick={() => downloadWithAuth(`/portfolio/resumes/${r.id}/export?format=docx`, `${r.title}.docx`)} className="zeno-btn-secondary py-1 px-2.5 text-xs"><Download className="h-3 w-3" /> DOCX</button>
                  <button type="button" onClick={() => downloadWithAuth(`/portfolio/resumes/${r.id}/export?format=md`, `${r.title}.md`)} className="zeno-btn-secondary py-1 px-2.5 text-xs"><Download className="h-3 w-3" /> Markdown</button>
                  <button type="button" onClick={() => downloadWithAuth(`/portfolio/resumes/${r.id}/export?format=html`, `${r.title}.html`)} className="zeno-btn-secondary py-1 px-2.5 text-xs"><Download className="h-3 w-3" /> Print HTML/PDF</button>
                </div>
              </div>
            ))}
          </div>
        </form>
      </div>

      <div className="space-y-2.5">
        {items.map((it) => (
          <div key={it.id} className="zeno-card p-4 flex items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <span className="rounded bg-zeno-accent-soft px-2 py-0.5 text-[10px] font-bold uppercase text-zeno-accent">{it.item_type}</span>
                <span className="rounded bg-zeno-elevated px-2 py-0.5 text-[10px] uppercase text-zeno-muted">{it.provenance.replace(/_/g, " ")}</span>
              </div>
              <div className="font-bold text-sm mt-1">{it.title} {it.organization && <span className="font-normal text-zeno-muted">· {it.organization}</span>}</div>
              <p className="text-xs text-zeno-muted mt-1">{it.description}</p>
            </div>
            <button onClick={async () => { await apiRequest(`/portfolio/items/${it.id}`, { method: "DELETE" }); load(); }} className="text-zeno-muted hover:text-zeno-rose" aria-label="Delete item"><Trash2 className="h-4 w-4" /></button>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ================= NEWS & CURRENT AFFAIRS ================= */
export function NewsPage() {
  const [data, setData] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [category, setCategory] = useState("");
  const [q, setQ] = useState("");
  const [bmOnly, setBmOnly] = useState(false);
  const [explainingId, setExplainingId] = useState<string | null>(null);
  const [explanations, setExplanations] = useState<Record<string, { text: string; meta: string }>>({});
  const [err, setErr] = useState("");

  const load = async (cat = category, search = q, saved = bmOnly) => {
    const params = new URLSearchParams();
    if (cat) params.set("category", cat);
    if (search.trim()) params.set("q", search.trim());
    if (saved) params.set("bookmarked_only", "true");
    setData(await apiRequest(`/intel/news?${params.toString()}`));
  };
  useEffect(() => { load(); }, [category, bmOnly]);

  const refresh = async () => {
    setBusy(true);
    setErr("");
    try {
      await apiRequest("/intel/news/refresh", { method: "POST" });
      await load();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const toggleBm = async (a: any) => {
    await apiRequest(`/intel/news/${a.id}/bookmark`, { method: a.is_bookmarked ? "DELETE" : "POST" });
    load();
  };

  const explain = async (a: any) => {
    setExplainingId(a.id);
    setErr("");
    try {
      const res = await apiRequest(`/intel/news/${a.id}/explain`, { method: "POST" });
      setExplanations((prev) => ({
        ...prev,
        [a.id]: { text: res.explanation, meta: `${res.provider} · ${res.model} · tailored for ${res.domain}` },
      }));
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setExplainingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Verified RSS Publishers &amp; AI Analysis</p>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">Daily News &amp; Current Affairs</h1>
        </div>
        <button onClick={refresh} disabled={busy} className="zeno-btn-primary">
          <RefreshCw className={`h-4 w-4 ${busy ? "animate-spin" : ""}`} /> Refresh live feeds
        </button>
      </div>
      {err && <div className="rounded-xl border border-zeno-rose/30 bg-zeno-rose/10 px-4 py-3 text-xs text-zeno-rose">{err}</div>}
      <div className="zeno-card p-4 flex flex-wrap items-center gap-3">
        <input
          className="zeno-input flex-1 min-w-[200px]"
          placeholder="Search headlines, publishers, topics…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") load(category, q, bmOnly); }}
        />
        <select className="zeno-input w-44" value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">All categories</option>
          {(data?.categories || []).map((c: string) => <option key={c} value={c}>{c}</option>)}
        </select>
        <label className="flex items-center gap-1.5 text-xs font-medium text-zeno-muted cursor-pointer">
          <input type="checkbox" checked={bmOnly} onChange={(e) => setBmOnly(e.target.checked)} /> Read later
        </label>
        <button onClick={() => load(category, q, bmOnly)} className="zeno-btn-secondary py-2 text-xs">Search</button>
      </div>
      {data && (
        <>
          <div className="rounded-xl border border-zeno-border bg-zeno-surface px-4 py-3 text-xs text-zeno-muted">
            <strong className="uppercase text-zeno-ink mr-2">Status: {data.source_status}</strong> {data.notice}
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            {data.articles.map((a: any) => (
              <div key={a.id} className="zeno-card p-5 space-y-2.5 flex flex-col justify-between">
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-[11px] text-zeno-muted">
                    <span className="font-semibold text-zeno-accent">{a.publisher}</span>
                    <span className="uppercase">{a.category}</span>
                  </div>
                  <a href={a.source_url} target="_blank" rel="noreferrer" className="block font-bold text-sm leading-snug hover:text-zeno-accent">
                    {a.headline}
                  </a>
                  <p className="text-xs text-zeno-muted line-clamp-3">{a.summary}</p>
                  {a.published_at && <div className="text-[11px] text-zeno-muted">{new Date(a.published_at).toLocaleString()}</div>}
                  {explanations[a.id] && (
                    <div className="rounded-xl bg-zeno-elevated p-3 text-xs space-y-1 whitespace-pre-wrap">
                      <div className="text-[10px] font-bold uppercase text-zeno-accent">{explanations[a.id].meta}</div>
                      {explanations[a.id].text}
                    </div>
                  )}
                </div>
                <div className="flex flex-wrap gap-2 pt-2 border-t border-zeno-border">
                  <button onClick={() => explain(a)} disabled={explainingId === a.id} className="zeno-btn-primary py-1.5 px-3 text-xs">
                    {explainingId === a.id ? "Analyzing…" : "AI Explain for me"}
                  </button>
                  <button onClick={() => toggleBm(a)} className="zeno-btn-secondary py-1.5 px-3 text-xs">
                    {a.is_bookmarked ? "Saved" : "Save"}
                  </button>
                  <a href={a.source_url} target="_blank" rel="noreferrer" className="zeno-btn-secondary py-1.5 px-3 text-xs">
                    Read <ExternalLink className="h-3 w-3" />
                  </a>
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

/* ================= OPPORTUNITIES ================= */
export function OpportunitiesPage() {
  const [rows, setRows] = useState<any[]>([]);
  const [filter, setFilter] = useState("");
  useEffect(() => {
    apiRequest(`/intel/opportunities${filter ? `?opportunity_type=${filter}` : ""}`).then(setRows);
  }, [filter]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Verified Official Portals</p>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">Global Opportunities</h1>
        </div>
        <select className="zeno-input sm:w-48" value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="">All categories</option>
          <option value="exam">Entrance Exams</option>
          <option value="internship">Internships</option>
          <option value="scholarship">Scholarships</option>
          <option value="hackathon">Hackathons</option>
          <option value="fellowship">Fellowships</option>
          <option value="certification">Certifications</option>
          <option value="govt_recruitment">Govt Recruitment</option>
        </select>
      </div>
      <div className="grid sm:grid-cols-2 gap-4">
        {rows.map((o) => (
          <div key={o.id} className="zeno-card p-5 flex flex-col justify-between gap-3">
            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-[11px]">
                <span className="rounded bg-zeno-accent-soft px-2 py-0.5 font-bold uppercase text-zeno-accent">{o.opportunity_type.replace(/_/g, " ")}</span>
                <span className="text-zeno-muted">{o.country}</span>
              </div>
              <h3 className="font-bold text-base">{o.title}</h3>
              <div className="text-xs font-medium text-zeno-muted">{o.organization}</div>
              <p className="text-xs text-zeno-muted">{o.eligibility}</p>
              <div className="text-[11px] text-zeno-amber font-medium">{o.deadline_note}</div>
            </div>
            <div className="flex items-center justify-between pt-2 border-t border-zeno-border">
              <span className="text-[10px] text-zeno-muted">Last checked: {o.last_verified_date}</span>
              <a href={o.official_url} target="_blank" rel="noreferrer" className="text-xs font-semibold text-zeno-accent inline-flex items-center gap-1 hover:underline">
                Official portal <ExternalLink className="h-3 w-3" />
              </a>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ================= ZENO NETWORK ================= */
export function NetworkPage() {
  const { user } = useAuth();
  const [tab, setTab] = useState<"discover" | "messages" | "communities">("discover");
  const [communities, setCommunities] = useState<any[]>([]);
  const [directory, setDirectory] = useState<any[]>([]);
  const [connections, setConnections] = useState<any[]>([]);
  const [searchQ, setSearchQ] = useState("");
  const [activePeer, setActivePeer] = useState<any>(null);
  const [dmMessages, setDmMessages] = useState<any[]>([]);
  const [dmInput, setDmInput] = useState("");
  const [activeComm, setActiveComm] = useState<any>(null);
  const [posts, setPosts] = useState<any[]>([]);
  const [postFilter, setPostFilter] = useState("");
  const [postForm, setPostForm] = useState({ title: "", body: "", post_type: "discussion", poll_options: "" });
  const [comments, setComments] = useState<Record<string, any[]>>({});
  const [commentInput, setCommentInput] = useState<Record<string, string>>({});
  const [showNewComm, setShowNewComm] = useState(false);
  const [newComm, setNewComm] = useState({ name: "", category: "study", description: "", rules: "", is_private: false });

  const load = async (q = searchQ) => {
    const [c, d, conn] = await Promise.all([
      apiRequest("/network/communities"),
      apiRequest(`/network/directory${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ""}`),
      apiRequest("/network/connections"),
    ]);
    setCommunities(c);
    setDirectory(d);
    setConnections(conn);
  };

  useEffect(() => { load(); }, []);

  const openComm = async (c: any, ptype = postFilter) => {
    setActiveComm(c);
    setTab("communities");
    setPosts(await apiRequest(`/network/communities/${c.id}/posts${ptype ? `?post_type=${ptype}` : ""}`));
  };

  const createCommunity = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiRequest("/network/communities", { method: "POST", body: JSON.stringify(newComm) });
    setNewComm({ name: "", category: "study", description: "", rules: "", is_private: false });
    setShowNewComm(false);
    load();
  };

  const publish = async (e: React.FormEvent) => {
    e.preventDefault();
    const opts = postForm.post_type === "poll" ? postForm.poll_options.split("\n").map((s) => s.trim()).filter(Boolean) : [];
    await apiRequest(`/network/communities/${activeComm.id}/posts`, {
      method: "POST",
      body: JSON.stringify({ title: postForm.title, body: postForm.body, post_type: postForm.post_type, poll_options: opts }),
    });
    setPostForm({ title: "", body: "", post_type: "discussion", poll_options: "" });
    openComm(activeComm);
  };

  const loadComments = async (postId: string) => {
    const rows = await apiRequest(`/network/posts/${postId}/comments`);
    setComments((prev) => ({ ...prev, [postId]: rows }));
  };

  const addComment = async (postId: string) => {
    const txt = (commentInput[postId] || "").trim();
    if (!txt) return;
    await apiRequest(`/network/posts/${postId}/comments`, { method: "POST", body: JSON.stringify({ body: txt }) });
    setCommentInput((prev) => ({ ...prev, [postId]: "" }));
    loadComments(postId);
  };

  const openChat = async (cn: any) => {
    setActivePeer(cn);
    const msgs = await apiRequest(`/network/messages/${cn.peer_id}`);
    setDmMessages(msgs);
    await apiRequest(`/network/messages/${cn.peer_id}/read`, { method: "POST" }).catch(() => {});
  };

  const sendDm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activePeer || !dmInput.trim()) return;
    await apiRequest("/network/messages", { method: "POST", body: JSON.stringify({ recipient_id: activePeer.peer_id, body: dmInput.trim() }) });
    setDmInput("");
    setDmMessages(await apiRequest(`/network/messages/${activePeer.peer_id}`));
  };

  const acceptedConns = connections.filter((c) => c.status === "accepted");

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Education-Focused Professional Network</p>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">ZENO Network</h1>
        </div>
        {(user as any)?.zeno_id && (
          <div className="rounded-xl border border-zeno-accent/30 bg-zeno-accent-soft px-3.5 py-2 text-xs">
            <span className="text-zeno-muted mr-1">Your ZENO ID:</span>
            <span className="font-mono font-bold text-zeno-accent">{(user as any).zeno_id}</span>
          </div>
        )}
      </div>

      <div className="flex flex-wrap gap-2 border-b border-zeno-border pb-3">
        {([["discover", "Discover & Search"], ["messages", `Messages (${acceptedConns.length})`], ["communities", `Communities (${communities.length})`]] as const).map(([k, lbl]) => (
          <button key={k} onClick={() => setTab(k)} className={tab === k ? "zeno-btn-primary py-2 text-xs" : "zeno-btn-secondary py-2 text-xs"}>
            {lbl}
          </button>
        ))}
      </div>

      {tab === "discover" && (
        <div className="grid lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 space-y-4">
            <form onSubmit={(e) => { e.preventDefault(); load(searchQ); }} className="zeno-card p-3 flex gap-2">
              <input className="zeno-input flex-1" placeholder="Search name, ZENO ID, college, city, skill (e.g. Python Pune B.Tech)…" value={searchQ} onChange={(e) => setSearchQ(e.target.value)} />
              <button className="zeno-btn-primary shrink-0 text-xs">Search</button>
            </form>
            <div className="zeno-card p-5 space-y-3">
              {directory.length === 0 && <p className="text-xs text-zeno-muted">No matching public profiles. Minor profiles remain private by default.</p>}
              {directory.map((u) => (
                <div key={u.id} className="flex items-center justify-between gap-3 border-b last:border-0 border-zeno-border pb-3 text-xs">
                  <div>
                    <div className="font-bold text-sm">{u.full_name} {u.zeno_id && <span className="ml-1 font-mono text-[10px] text-zeno-accent">{u.zeno_id}</span>}</div>
                    <div className="text-zeno-muted capitalize">{u.role} · {u.headline} {u.institution ? `· ${u.institution}` : ""} {u.city ? `· ${u.city}` : ""}</div>
                  </div>
                  <button onClick={async () => { await apiRequest("/network/connections/request", { method: "POST", body: JSON.stringify({ addressee_id: u.id }) }); load(); }} className="zeno-btn-secondary py-1.5 text-xs shrink-0">
                    Connect
                  </button>
                </div>
              ))}
            </div>
          </div>
          <div className="zeno-card p-5 space-y-3">
            <h2 className="font-bold text-sm">Connection Requests &amp; Peers</h2>
            {connections.length === 0 && <p className="text-xs text-zeno-muted">No connections yet.</p>}
            {connections.map((cn) => (
              <div key={cn.id} className="flex items-center justify-between text-xs border-b last:border-0 border-zeno-border pb-2">
                <div>
                  <div className="font-semibold">{cn.peer_name}</div>
                  <div className="text-zeno-muted capitalize">{cn.status}</div>
                </div>
                <div className="flex gap-2">
                  {cn.direction === "incoming" && cn.status === "pending" && (
                    <button onClick={async () => { await apiRequest(`/network/connections/${cn.id}`, { method: "PATCH", body: JSON.stringify({ status: "accepted" }) }); load(); }} className="text-zeno-teal font-semibold">Accept</button>
                  )}
                  <button onClick={async () => { await apiRequest(`/network/connections/${cn.id}`, { method: "DELETE" }); load(); }} className="text-zeno-muted hover:text-zeno-rose">Remove</button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "messages" && (
        <div className="grid lg:grid-cols-3 gap-4 min-h-[420px]">
          <div className="zeno-card p-3 space-y-1">
            <div className="px-2 py-1 text-[11px] font-bold uppercase text-zeno-muted">Connected Peers</div>
            {acceptedConns.length === 0 && <p className="px-2 py-4 text-xs text-zeno-muted">Accept a connection to start messaging.</p>}
            {acceptedConns.map((cn) => (
              <button key={cn.id} onClick={() => openChat(cn)} className={`w-full text-left rounded-xl px-3 py-2 text-xs ${activePeer?.peer_id === cn.peer_id ? "bg-zeno-accent-soft text-zeno-accent font-semibold" : "hover:bg-zeno-elevated"}`}>
                {cn.peer_name}
              </button>
            ))}
          </div>
          <div className="lg:col-span-2 zeno-card flex flex-col max-h-[480px]">
            {!activePeer ? (
              <div className="p-12 text-center text-xs text-zeno-muted">Select a connection to view or send messages.</div>
            ) : (
              <>
                <div className="border-b border-zeno-border px-4 py-3 text-sm font-bold">{activePeer.peer_name}</div>
                <div className="flex-1 overflow-y-auto p-4 space-y-2.5">
                  {dmMessages.map((m) => (
                    <div key={m.id} className={`flex flex-col ${m.sender_id === user?.id ? "items-end" : "items-start"}`}>
                      <div className={`max-w-[80%] rounded-2xl px-3.5 py-2 text-xs ${m.sender_id === user?.id ? "bg-zeno-accent text-white" : "bg-zeno-elevated"}`}>
                        {m.body}
                      </div>
                      <span className="text-[10px] text-zeno-muted mt-0.5">{new Date(m.created_at).toLocaleTimeString()}</span>
                    </div>
                  ))}
                </div>
                <form onSubmit={sendDm} className="border-t border-zeno-border p-3 flex gap-2">
                  <input className="zeno-input flex-1" required placeholder="Write a message…" value={dmInput} onChange={(e) => setDmInput(e.target.value)} />
                  <button className="zeno-btn-primary text-xs">Send</button>
                </form>
              </>
            )}
          </div>
        </div>
      )}

      {tab === "communities" && (
        <div className="grid lg:grid-cols-3 gap-6">
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="font-bold text-sm">Communities</h2>
              <button onClick={() => setShowNewComm(!showNewComm)} className="zeno-btn-primary py-1 px-2.5 text-xs">Create</button>
            </div>
            {showNewComm && (
              <form onSubmit={createCommunity} className="zeno-card p-4 space-y-2">
                <input className="zeno-input text-xs" required minLength={3} placeholder="Community name *" value={newComm.name} onChange={(e) => setNewComm({ ...newComm, name: e.target.value })} />
                <input className="zeno-input text-xs" required minLength={5} placeholder="Description *" value={newComm.description} onChange={(e) => setNewComm({ ...newComm, description: e.target.value })} />
                <input className="zeno-input text-xs" placeholder="Rules (optional)" value={newComm.rules} onChange={(e) => setNewComm({ ...newComm, rules: e.target.value })} />
                <button className="zeno-btn-primary w-full py-1.5 text-xs">Create community</button>
              </form>
            )}
            {communities.map((c) => (
              <div key={c.id} className="zeno-card p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <div className="font-bold text-sm">{c.name}</div>
                  <span className="text-[10px] text-zeno-muted">{c.member_count}</span>
                </div>
                <p className="text-xs text-zeno-muted">{c.description}</p>
                <div className="flex gap-2">
                  {!c.joined ? (
                    <button onClick={async () => { await apiRequest(`/network/communities/${c.id}/join`, { method: "POST" }); load(); }} className="zeno-btn-primary py-1.5 text-xs">Join</button>
                  ) : (
                    <button onClick={async () => { await apiRequest(`/network/communities/${c.id}/leave`, { method: "DELETE" }); load(); }} className="zeno-btn-secondary py-1.5 text-xs">Leave</button>
                  )}
                  <button onClick={() => openComm(c)} className="zeno-btn-secondary py-1.5 text-xs">Open feed</button>
                </div>
              </div>
            ))}
          </div>
          <div className="lg:col-span-2">
            {!activeComm ? (
              <div className="zeno-card p-8 text-center text-xs text-zeno-muted">Select a community to view discussions, polls, and Looking for Teammates posts.</div>
            ) : (
              <div className="zeno-card p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-bold text-base">{activeComm.name}</h2>
                  <select className="zeno-input w-48 py-1 text-xs" value={postFilter} onChange={(e) => { setPostFilter(e.target.value); openComm(activeComm, e.target.value); }}>
                    <option value="">All posts</option>
                    <option value="looking_for_teammates">Looking for Teammates</option>
                    <option value="project_collab">Project Collab</option>
                    <option value="poll">Polls</option>
                    <option value="question">Questions</option>
                  </select>
                </div>
                <form onSubmit={publish} className="space-y-2 border-b border-zeno-border pb-4">
                  <div className="flex gap-2">
                    <select className="zeno-input w-48 text-xs" value={postForm.post_type} onChange={(e) => setPostForm({ ...postForm, post_type: e.target.value })}>
                      <option value="discussion">Discussion</option>
                      <option value="looking_for_teammates">Looking for Teammates</option>
                      <option value="project_collab">Project Collab</option>
                      <option value="question">Question</option>
                      <option value="poll">Poll</option>
                      <option value="achievement">Achievement</option>
                    </select>
                    <input className="zeno-input flex-1 text-xs" required minLength={3} placeholder="Post title *" value={postForm.title} onChange={(e) => setPostForm({ ...postForm, title: e.target.value })} />
                  </div>
                  <textarea className="zeno-input text-xs" required minLength={5} placeholder="Share details, hackathon idea, or question…" value={postForm.body} onChange={(e) => setPostForm({ ...postForm, body: e.target.value })} />
                  {postForm.post_type === "poll" && (
                    <textarea className="zeno-input text-xs" placeholder="Poll options (one per line)" value={postForm.poll_options} onChange={(e) => setPostForm({ ...postForm, poll_options: e.target.value })} />
                  )}
                  <button type="submit" className="zeno-btn-primary py-2 text-xs">Publish post</button>
                </form>
                <div className="space-y-3">
                  {posts.length === 0 && <p className="text-xs text-zeno-muted">No posts yet. Start the conversation.</p>}
                  {posts.map((p) => (
                    <div key={p.id} className="rounded-xl border border-zeno-border p-3.5 text-xs space-y-2">
                      <div className="flex justify-between">
                        <span className="font-bold">{p.author_name}</span>
                        <span className="uppercase text-[10px] text-zeno-accent font-semibold">{p.post_type.replace(/_/g, " ")}</span>
                      </div>
                      <div className="font-semibold text-sm">{p.title}</div>
                      <p className="text-zeno-muted">{p.body}</p>
                      {p.poll_tally?.length > 0 && (
                        <div className="space-y-1 pt-1">
                          {p.poll_tally.map((opt: any, idx: number) => (
                            <button
                              key={idx}
                              onClick={async () => { await apiRequest(`/network/posts/${p.id}/vote`, { method: "POST", body: JSON.stringify({ option_index: idx }) }); openComm(activeComm); }}
                              className={`w-full flex justify-between rounded-lg border px-3 py-1.5 text-left ${p.my_vote === idx ? "border-zeno-accent bg-zeno-accent-soft font-bold" : "border-zeno-border"}`}
                            >
                              <span>{opt.label}</span><span>{opt.votes} vote(s)</span>
                            </button>
                          ))}
                        </div>
                      )}
                      <div className="pt-1 flex items-center gap-3">
                        <button onClick={() => loadComments(p.id)} className="text-zeno-accent font-semibold">Comments ({p.comments_count})</button>
                      </div>
                      {comments[p.id] && (
                        <div className="space-y-1.5 pl-3 border-l-2 border-zeno-border">
                          {comments[p.id].map((cm) => (
                            <div key={cm.id}><strong>{cm.author_name}:</strong> {cm.body}</div>
                          ))}
                          <div className="flex gap-1.5 pt-1">
                            <input className="zeno-input py-1 text-xs" placeholder="Write a comment…" value={commentInput[p.id] || ""} onChange={(e) => setCommentInput((prev) => ({ ...prev, [p.id]: e.target.value }))} />
                            <button onClick={() => addComment(p.id)} className="zeno-btn-secondary py-1 px-2.5 text-xs">Reply</button>
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/* ================= SETTINGS & PRIVACY ================= */
export function SettingsPage() {
  const { user, logout, refreshUser } = useAuth();
  const [consents, setConsents] = useState<any[]>([]);
  const [exportMsg, setExportMsg] = useState("");
  const [mfaStatus, setMfaStatus] = useState<{ mfa_enabled: boolean; setup_pending: boolean; recovery_codes_remaining: number } | null>(null);
  const [mfaPwd, setMfaPwd] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [mfaSecret, setMfaSecret] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const [mfaMsg, setMfaMsg] = useState("");
  const [mfaErr, setMfaErr] = useState("");

  const load = async () => {
    const [c, m] = await Promise.all([
      apiRequest("/privacy/consents"),
      apiRequest("/auth/mfa/status").catch(() => null),
    ]);
    setConsents(c);
    if (m) setMfaStatus(m);
  };
  useEffect(() => { load(); }, []);

  const toggleConsent = async (type: string, granted: boolean) => {
    await apiRequest("/privacy/consents", { method: "POST", body: JSON.stringify({ consent_type: type, granted }) });
    load();
  };

  const startMfaSetup = async () => {
    setMfaErr(""); setMfaMsg("");
    try {
      const res = await apiRequest("/auth/mfa/setup", { method: "POST", body: JSON.stringify({ password: mfaPwd }) });
      setMfaSecret({ secret: res.secret, otpauth_uri: res.otpauth_uri });
      setMfaPwd("");
      load();
    } catch (err: any) { setMfaErr(err.message || "Could not start MFA setup."); }
  };

  const enableMfa = async () => {
    setMfaErr(""); setMfaMsg("");
    try {
      const res = await apiRequest("/auth/mfa/enable", { method: "POST", body: JSON.stringify({ code: mfaCode }) });
      setRecoveryCodes(res.recovery_codes || []);
      setMfaSecret(null); setMfaCode("");
      setMfaMsg("Two-factor authentication enabled. Save your recovery codes below.");
      await refreshUser();
      load();
    } catch (err: any) { setMfaErr(err.message || "Invalid verification code."); }
  };

  const disableMfa = async () => {
    setMfaErr(""); setMfaMsg("");
    try {
      await apiRequest("/auth/mfa/disable", { method: "POST", body: JSON.stringify({ password: mfaPwd, code: mfaCode }) });
      setMfaPwd(""); setMfaCode(""); setRecoveryCodes([]);
      setMfaMsg("Two-factor authentication disabled.");
      await refreshUser();
      load();
    } catch (err: any) { setMfaErr(err.message || "Could not disable MFA."); }
  };

  const exportData = async () => {
    const data = await apiRequest("/privacy/export");
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "zeno-my-data-export.json";
    a.click();
    URL.revokeObjectURL(url);
    setExportMsg("Data archive downloaded.");
  };

  const deleteAccount = async () => {
    if (!window.confirm("Permanently deactivate and anonymize your ZENO account?")) return;
    await apiRequest("/privacy/account", { method: "DELETE" });
    await logout();
  };

  return (
    <div className="space-y-6 max-w-2xl">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">DPDP &amp; Privacy Controls</p>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">Settings &amp; Privacy</h1>
      </div>

      <div className="zeno-card p-6 space-y-3">
        <h2 className="font-bold text-sm flex items-center gap-2"><Shield className="h-4 w-4 text-zeno-teal" /> Account Identity</h2>
        <div className="text-sm">{user?.full_name} · <span className="text-zeno-muted">{user?.email}</span></div>
        <div className="text-xs text-zeno-muted capitalize">Role: {user?.role} · Country: {user?.country} {user?.is_minor ? "· Minor safeguards active" : ""}</div>
      </div>

      <div className="zeno-card p-6 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="font-bold text-sm">Two-Factor Authentication (Optional TOTP)</h2>
          <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${mfaStatus?.mfa_enabled ? "bg-zeno-emerald/15 text-zeno-emerald" : "bg-zeno-elevated text-zeno-muted"}`}>
            {mfaStatus?.mfa_enabled ? "Enabled" : "Not enabled"}
          </span>
        </div>
        {mfaErr && <div className="rounded-lg bg-zeno-rose/10 px-3 py-2 text-xs text-zeno-rose">{mfaErr}</div>}
        {mfaMsg && <div className="rounded-lg bg-zeno-emerald/10 px-3 py-2 text-xs text-zeno-emerald">{mfaMsg}</div>}
        {!mfaStatus?.mfa_enabled ? (
          <div className="space-y-3 text-xs">
            {!mfaSecret ? (
              <div className="flex flex-col sm:flex-row gap-2">
                <input className="zeno-input flex-1" type="password" placeholder="Confirm current password" value={mfaPwd} onChange={(e) => setMfaPwd(e.target.value)} />
                <button onClick={startMfaSetup} disabled={!mfaPwd} className="zeno-btn-primary py-2 text-xs">Start MFA setup</button>
              </div>
            ) : (
              <div className="space-y-2 rounded-xl border border-zeno-border bg-zeno-elevated p-3">
                <div className="font-semibold">Add this secret key to your authenticator app (RFC 6238):</div>
                <div className="font-mono break-all select-all rounded bg-zeno-surface px-2.5 py-1.5 border border-zeno-border">{mfaSecret.secret}</div>
                <div className="flex flex-col sm:flex-row gap-2 pt-1">
                  <input className="zeno-input flex-1 font-mono tracking-widest" placeholder="Enter 6-digit code" value={mfaCode} onChange={(e) => setMfaCode(e.target.value)} />
                  <button onClick={enableMfa} className="zeno-btn-primary py-2 text-xs">Verify &amp; enable</button>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-2 text-xs">
            <div className="text-zeno-muted">Recovery codes remaining: <strong className="text-zeno-ink">{mfaStatus.recovery_codes_remaining}</strong></div>
            <div className="grid sm:grid-cols-3 gap-2">
              <input className="zeno-input" type="password" placeholder="Current password" value={mfaPwd} onChange={(e) => setMfaPwd(e.target.value)} />
              <input className="zeno-input font-mono" placeholder="6-digit or recovery code" value={mfaCode} onChange={(e) => setMfaCode(e.target.value)} />
              <button onClick={disableMfa} className="rounded-xl border border-zeno-rose/40 px-3 py-2 font-semibold text-zeno-rose hover:bg-zeno-rose/10">Disable MFA</button>
            </div>
          </div>
        )}
        {recoveryCodes.length > 0 && (
          <div className="rounded-xl border border-zeno-amber/40 bg-zeno-amber/10 p-3 space-y-1.5 text-xs">
            <div className="font-bold">Single-use recovery codes (save now — shown once):</div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 font-mono">
              {recoveryCodes.map((c) => <span key={c} className="rounded bg-zeno-surface px-2 py-1 text-center border border-zeno-border">{c}</span>)}
            </div>
          </div>
        )}
      </div>

      <div className="zeno-card p-6 space-y-3">
        <h2 className="font-bold text-sm">Consent Management</h2>
        {consents.map((c) => (
          <label key={c.consent_type} className="flex items-center justify-between text-sm py-1.5">
            <span className="capitalize">{c.consent_type.replace(/_/g, " ")}</span>
            <input type="checkbox" checked={c.granted} onChange={(e) => toggleConsent(c.consent_type, e.target.checked)} />
          </label>
        ))}
      </div>

      <div className="zeno-card p-6 space-y-3">
        <h2 className="font-bold text-sm">Your Data Rights</h2>
        <div className="flex flex-wrap gap-3">
          <button onClick={exportData} className="zeno-btn-secondary"><Download className="h-4 w-4" /> Export my data (JSON)</button>
          <button onClick={deleteAccount} className="rounded-xl border border-zeno-rose/40 px-4 py-2 text-sm font-semibold text-zeno-rose hover:bg-zeno-rose/10">Delete account</button>
        </div>
        {exportMsg && <div className="text-xs text-zeno-teal flex items-center gap-1"><CheckCircle2 className="h-3.5 w-3.5" /> {exportMsg}</div>}
      </div>
    </div>
  );
}
