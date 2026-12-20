import React, { useEffect, useState } from "react";
import { BookOpen, ClipboardCheck, FileUp, Shield, Users } from "lucide-react";
import { apiRequest } from "../../api/client";

/* ================= TEACHER PORTAL ================= */
export function TeacherDashboardPage() {
  const [data, setData] = useState<any>(null);
  const [form, setForm] = useState({ name: "", subject: "", grade_or_semester: "" });

  const load = async () => setData(await apiRequest("/teacher/dashboard"));
  useEffect(() => { load(); }, []);

  const createClass = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiRequest("/teacher/classrooms", { method: "POST", body: JSON.stringify(form) });
    setForm({ name: "", subject: "", grade_or_semester: "" });
    load();
  };

  if (!data) return <div className="py-12 text-center text-sm text-zeno-muted">Loading teacher portal…</div>;

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Dedicated Teacher Workspace</p>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">Academic Management Console</h1>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { label: "Classrooms", value: data.classrooms_count, icon: BookOpen },
          { label: "Enrolled students", value: data.total_students, icon: Users },
          { label: "Pending evaluations", value: data.pending_evaluations, icon: ClipboardCheck },
          { label: "Learning materials", value: data.materials_count, icon: FileUp },
        ].map(({ label, value, icon: Icon }) => (
          <div key={label} className="zeno-card p-5">
            <div className="flex items-center justify-between text-xs font-semibold uppercase text-zeno-muted">
              <span>{label}</span><Icon className="h-4 w-4 text-zeno-accent" />
            </div>
            <div className="mt-2 text-2xl font-extrabold">{value}</div>
          </div>
        ))}
      </div>

      <form onSubmit={createClass} className="zeno-card p-5 space-y-3">
        <h2 className="font-bold text-sm">Create a New Classroom</h2>
        <div className="grid sm:grid-cols-4 gap-2">
          <input className="zeno-input" required placeholder="Classroom name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <input className="zeno-input" required placeholder="Subject" value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })} />
          <input className="zeno-input" placeholder="Class / Sem" value={form.grade_or_semester} onChange={(e) => setForm({ ...form, grade_or_semester: e.target.value })} />
          <button type="submit" className="zeno-btn-primary">Create</button>
        </div>
      </form>

      <div className="grid sm:grid-cols-2 gap-4">
        {data.classrooms.map((c: any) => (
          <div key={c.id} className="zeno-card p-5 space-y-2">
            <div className="flex items-center justify-between">
              <div className="font-bold text-base">{c.name}</div>
              <span className="rounded-lg bg-zeno-accent-soft px-2.5 py-1 text-xs font-mono font-bold text-zeno-accent">{c.invite_code}</span>
            </div>
            <div className="text-xs text-zeno-muted">{c.subject} · {c.grade_or_semester} · {c.student_count} student(s)</div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function TeacherClassroomsPage() {
  const [classes, setClasses] = useState<any[]>([]);
  const [detail, setDetail] = useState<any>(null);
  const [asgForm, setAsgForm] = useState({ title: "", description: "", max_marks: 100 });
  const [matTitle, setMatTitle] = useState("");
  const [subs, setSubs] = useState<any[]>([]);
  const [msg, setMsg] = useState("");
  const [bank, setBank] = useState<any[]>([]);
  const [exams, setExams] = useState<any[]>([]);
  const [examResults, setExamResults] = useState<any>(null);
  const [qForm, setQForm] = useState({ subject: "", topic: "", difficulty: "medium", prompt: "", opt0: "", opt1: "", opt2: "", opt3: "", correct_answer: 0 });
  const [aiGen, setAiGen] = useState({ subject: "", topic: "", difficulty: "medium", question_count: 5 });
  const [aiDrafts, setAiDrafts] = useState<any[]>([]);
  const [examForm, setExamForm] = useState({ title: "", duration_minutes: 60, negative_marking: 0, max_violations: 3, auto_submit_on_limit: false });

  const loadExtras = async () => {
    const [b, ex] = await Promise.all([apiRequest("/exams/question-bank"), apiRequest("/exams/available")]);
    setBank(b);
    setExams(ex);
  };

  useEffect(() => {
    apiRequest("/teacher/classrooms").then((rows) => {
      setClasses(rows);
      if (rows.length) openClass(rows[0].id);
    });
    loadExtras().catch(() => {});
  }, []);

  const addQuestion = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiRequest("/exams/question-bank", {
      method: "POST",
      body: JSON.stringify({
        subject: qForm.subject || detail?.subject || "General",
        topic: qForm.topic,
        difficulty: qForm.difficulty,
        question_type: "mcq",
        prompt: qForm.prompt,
        options: [qForm.opt0, qForm.opt1, qForm.opt2, qForm.opt3].filter(Boolean),
        correct_answer: Number(qForm.correct_answer),
      }),
    });
    setQForm({ subject: "", topic: "", difficulty: "medium", prompt: "", opt0: "", opt1: "", opt2: "", opt3: "", correct_answer: 0 });
    setMsg("Question added to reusable bank.");
    loadExtras();
  };

  const runAiGen = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/exams/question-bank/generate", { method: "POST", body: JSON.stringify(aiGen) });
      setAiDrafts(res.draft_questions || []);
      setMsg(`Generated ${res.draft_questions?.length || 0} draft question(s) via ${res.provider}/${res.model}. Review before saving.`);
    } catch (err: any) {
      setMsg(err.message);
    }
  };

  const saveAiDrafts = async () => {
    const payload = aiDrafts.map((q) => ({
      subject: aiGen.subject || detail?.subject || "General",
      topic: q.topic || aiGen.topic,
      difficulty: q.difficulty || aiGen.difficulty,
      question_type: q.question_type || "mcq",
      prompt: q.prompt,
      options: q.options || [],
      correct_answer: q.correct_answer ?? 0,
      explanation: q.explanation || "",
      marks: q.marks || 1,
    }));
    const res = await apiRequest("/exams/question-bank/import", { method: "POST", body: JSON.stringify({ questions: payload }) });
    setAiDrafts([]);
    setMsg(`Approved & imported ${res.imported_count} question(s) into bank.`);
    loadExtras();
  };

  const publishTimedExam = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || !bank.length) {
      setMsg("Add questions to the question bank first.");
      return;
    }
    const res = await apiRequest("/exams", {
      method: "POST",
      body: JSON.stringify({
        classroom_id: detail.id,
        title: examForm.title,
        subject: detail.subject,
        duration_minutes: Number(examForm.duration_minutes) || 60,
        negative_marking: Number(examForm.negative_marking) || 0,
        max_violations: Number(examForm.max_violations) || 3,
        auto_submit_on_limit: examForm.auto_submit_on_limit,
        question_ids: bank.map((q) => q.id),
      }),
    });
    setExamForm({ title: "", duration_minutes: 60, negative_marking: 0, max_violations: 3, auto_submit_on_limit: false });
    setMsg(`Published timed exam "${res.title}" (${res.question_count} Qs, ${res.duration_minutes} min).`);
    loadExtras();
  };

  const openClass = async (id: string) => setDetail(await apiRequest(`/teacher/classrooms/${id}`));

  const addAssignment = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiRequest(`/teacher/classrooms/${detail.id}/assignments`, { method: "POST", body: JSON.stringify(asgForm) });
    setAsgForm({ title: "", description: "", max_marks: 100 });
    openClass(detail.id);
  };

  const uploadMaterial = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !detail) return;
    const fd = new FormData();
    fd.append("title", matTitle || file.name);
    fd.append("file", file);
    await apiRequest(`/teacher/classrooms/${detail.id}/materials`, { method: "POST", body: fd });
    setMatTitle("");
    setMsg(`Material uploaded to ${detail.name}`);
    openClass(detail.id);
  };

  const loadSubs = async (asgId: string) => setSubs(await apiRequest(`/teacher/assignments/${asgId}/submissions`));

  const gradeSub = async (subId: string) => {
    const raw = window.prompt("Marks to award:");
    if (raw === null) return;
    await apiRequest(`/teacher/submissions/${subId}/grade`, {
      method: "POST",
      body: JSON.stringify({ marks_awarded: Number(raw), feedback: "Evaluated by faculty." }),
    });
    setMsg("Submission graded and logged as teacher_submitted verified record.");
    if (detail.assignments[0]) loadSubs(detail.assignments[0].id);
  };

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-extrabold tracking-tight">Classrooms, Materials &amp; Grading</h1>
      {msg && <div className="rounded-xl border border-zeno-teal/30 bg-zeno-teal/10 px-4 py-2 text-xs text-zeno-teal font-medium">{msg}</div>}
      <div className="flex flex-wrap gap-2">
        {classes.map((c) => (
          <button key={c.id} onClick={() => openClass(c.id)} className={detail?.id === c.id ? "zeno-btn-primary py-2 text-xs" : "zeno-btn-secondary py-2 text-xs"}>
            {c.name}
          </button>
        ))}
      </div>
      {detail && (
        <div className="grid lg:grid-cols-2 gap-6">
          <div className="zeno-card p-5 space-y-3">
            <h2 className="font-bold text-sm">Learning Materials ({detail.materials.length})</h2>
            <div className="flex gap-2">
              <input className="zeno-input" placeholder="Material title" value={matTitle} onChange={(e) => setMatTitle(e.target.value)} />
              <label className="zeno-btn-primary cursor-pointer shrink-0 text-xs">
                <FileUp className="h-4 w-4" /> Upload
                <input type="file" className="hidden" onChange={uploadMaterial} />
              </label>
            </div>
            {detail.materials.map((m: any) => (
              <div key={m.id} className="text-xs border-b border-zeno-border pb-2">
                <div className="font-semibold">{m.title}</div>
                <div className="text-zeno-muted">{m.subject} {m.unit && `· ${m.unit}`}</div>
              </div>
            ))}
          </div>

          <div className="zeno-card p-5 space-y-3">
            <h2 className="font-bold text-sm">Assignments &amp; Grading</h2>
            <form onSubmit={addAssignment} className="flex gap-2">
              <input className="zeno-input" required placeholder="Assignment title" value={asgForm.title} onChange={(e) => setAsgForm({ ...asgForm, title: e.target.value })} />
              <input className="zeno-input w-20" type="number" value={asgForm.max_marks} onChange={(e) => setAsgForm({ ...asgForm, max_marks: Number(e.target.value) })} />
              <button className="zeno-btn-primary shrink-0 text-xs">Add</button>
            </form>
            {detail.assignments.map((a: any) => (
              <div key={a.id} className="flex items-center justify-between text-xs border-b border-zeno-border pb-2">
                <div><strong>{a.title}</strong> ({a.max_marks} pts) · {a.submission_count} submission(s)</div>
                <button onClick={() => loadSubs(a.id)} className="text-zeno-accent font-semibold">Review</button>
              </div>
            ))}
            {subs.map((s) => (
              <div key={s.id} className="rounded-lg bg-zeno-elevated p-3 text-xs space-y-1">
                <div className="flex justify-between font-bold"><span>{s.student_name}</span><span>{s.status} {s.marks_awarded !== null ? `(${s.marks_awarded})` : ""}</span></div>
                <p className="text-zeno-muted">{s.content}</p>
                {s.status !== "graded" && <button onClick={() => gradeSub(s.id)} className="text-zeno-accent font-semibold">Award marks</button>}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Question Bank, AI Question Generator & Timed Exams */}
      <div className="grid lg:grid-cols-2 gap-6">
        <form onSubmit={addQuestion} className="zeno-card p-5 space-y-3">
          <h2 className="font-bold text-sm">Reusable Question Bank ({bank.length})</h2>
          <div className="grid grid-cols-2 gap-2">
            <input className="zeno-input text-xs" required placeholder="Subject *" value={qForm.subject} onChange={(e) => setQForm({ ...qForm, subject: e.target.value })} />
            <input className="zeno-input text-xs" placeholder="Topic" value={qForm.topic} onChange={(e) => setQForm({ ...qForm, topic: e.target.value })} />
          </div>
          <textarea className="zeno-input text-xs min-h-[60px]" required placeholder="Question prompt *" value={qForm.prompt} onChange={(e) => setQForm({ ...qForm, prompt: e.target.value })} />
          <div className="grid grid-cols-2 gap-2">
            <input className="zeno-input text-xs" required placeholder="Option A *" value={qForm.opt0} onChange={(e) => setQForm({ ...qForm, opt0: e.target.value })} />
            <input className="zeno-input text-xs" required placeholder="Option B *" value={qForm.opt1} onChange={(e) => setQForm({ ...qForm, opt1: e.target.value })} />
            <input className="zeno-input text-xs" placeholder="Option C" value={qForm.opt2} onChange={(e) => setQForm({ ...qForm, opt2: e.target.value })} />
            <input className="zeno-input text-xs" placeholder="Option D" value={qForm.opt3} onChange={(e) => setQForm({ ...qForm, opt3: e.target.value })} />
          </div>
          <div className="flex gap-2">
            <select className="zeno-input text-xs" value={qForm.correct_answer} onChange={(e) => setQForm({ ...qForm, correct_answer: Number(e.target.value) })}>
              <option value={0}>Correct: Option A</option>
              <option value={1}>Correct: Option B</option>
              <option value={2}>Correct: Option C</option>
              <option value={3}>Correct: Option D</option>
            </select>
            <select className="zeno-input text-xs" value={qForm.difficulty} onChange={(e) => setQForm({ ...qForm, difficulty: e.target.value })}>
              <option value="easy">Easy</option>
              <option value="medium">Medium</option>
              <option value="hard">Hard</option>
            </select>
            <button type="submit" className="zeno-btn-primary shrink-0 text-xs">Save Q</button>
          </div>
        </form>

        <div className="zeno-card p-5 space-y-3">
          <h2 className="font-bold text-sm">AI-Assisted Question Generator (Draft Review)</h2>
          <form onSubmit={runAiGen} className="grid sm:grid-cols-2 gap-2">
            <input className="zeno-input text-xs" required placeholder="Subject *" value={aiGen.subject} onChange={(e) => setAiGen({ ...aiGen, subject: e.target.value })} />
            <input className="zeno-input text-xs" required placeholder="Topic *" value={aiGen.topic} onChange={(e) => setAiGen({ ...aiGen, topic: e.target.value })} />
            <input className="zeno-input text-xs" type="number" min={1} max={50} value={aiGen.question_count} onChange={(e) => setAiGen({ ...aiGen, question_count: Number(e.target.value) })} />
            <button type="submit" className="zeno-btn-primary text-xs">Generate drafts</button>
          </form>
          {aiDrafts.length > 0 && (
            <div className="space-y-2 max-h-40 overflow-y-auto text-xs">
              {aiDrafts.map((d, i) => <div key={i} className="rounded bg-zeno-elevated p-2"><strong>{i + 1}.</strong> {d.prompt}</div>)}
              <button onClick={saveAiDrafts} className="zeno-btn-primary w-full py-1.5 text-xs">Approve &amp; Save to Bank</button>
            </div>
          )}
          <form onSubmit={publishTimedExam} className="border-t border-zeno-border pt-3 space-y-2">
            <div className="font-bold text-xs uppercase text-zeno-muted">Publish Timed Exam (uses all {bank.length} bank Qs)</div>
            <div className="grid sm:grid-cols-3 gap-2">
              <input className="zeno-input text-xs sm:col-span-2" required placeholder="Exam title *" value={examForm.title} onChange={(e) => setExamForm({ ...examForm, title: e.target.value })} />
              <input className="zeno-input text-xs" type="number" min={5} max={360} required placeholder="Minutes *" value={examForm.duration_minutes} onChange={(e) => setExamForm({ ...examForm, duration_minutes: Number(e.target.value) })} />
            </div>
            <button type="submit" className="zeno-btn-primary w-full py-2 text-xs">Publish Timed Exam</button>
          </form>
        </div>
      </div>

      {exams.length > 0 && (
        <div className="zeno-card p-5 space-y-3">
          <h2 className="font-bold text-sm">Published Exams &amp; Analytics</h2>
          <div className="space-y-2 text-xs">
            {exams.map((ex) => (
              <div key={ex.id} className="flex items-center justify-between border-b border-zeno-border pb-2">
                <div><strong>{ex.title}</strong> · {ex.question_count} Qs · {ex.duration_minutes} min</div>
                <button onClick={async () => setExamResults(await apiRequest(`/exams/${ex.id}/results`))} className="text-zeno-accent font-semibold">View Results</button>
              </div>
            ))}
          </div>
          {examResults && (
            <div className="rounded-xl bg-zeno-elevated p-4 text-xs space-y-2">
              <div className="font-bold">{examResults.title} — Attempts: {examResults.attempts_count} · Avg: {examResults.average_percentage}% · Flagged: {examResults.flagged_attempts}</div>
              {examResults.results.map((r: any) => (
                <div key={r.attempt_id} className="flex justify-between">
                  <span>{r.student_name} ({r.status})</span>
                  <span>{r.score} ({r.percentage}%) · Violations: {r.violation_count}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ================= ADMIN CONSOLE ================= */
export function AdminDashboardPage() {
  const [data, setData] = useState<any>(null);
  useEffect(() => { apiRequest("/admin/overview").then(setData); }, []);
  if (!data) return <div className="py-12 text-center text-sm text-zeno-muted">Loading admin console…</div>;
  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Tenant-Scoped Governance</p>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">{data.institution}</h1>
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          ["Total Users", data.total_users],
          ["Students", data.students],
          ["Teachers", data.teachers],
          ["Open Reports", data.open_reports],
        ].map(([k, v]) => (
          <div key={String(k)} className="zeno-card p-5">
            <div className="text-xs font-semibold uppercase text-zeno-muted">{k}</div>
            <div className="text-2xl font-extrabold mt-2">{v}</div>
          </div>
        ))}
      </div>
      <div className="zeno-card p-5 space-y-3">
        <h2 className="font-bold text-sm flex items-center gap-2"><Shield className="h-4 w-4 text-zeno-teal" /> Recent Audit Logs</h2>
        <div className="space-y-1.5 text-xs font-mono">
          {data.recent_audit_logs.slice(0, 15).map((l: any) => (
            <div key={l.id} className="flex justify-between border-b border-zeno-border pb-1.5">
              <span>{l.action} ({l.actor_role || "anon"})</span>
              <span className={l.outcome === "denied" ? "text-zeno-rose font-bold" : "text-zeno-teal"}>{l.outcome}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ================= PARENT / GUARDIAN PORTAL ================= */
export function ParentDashboardPage() {
  const [students, setStudents] = useState<any[]>([]);
  const [email, setEmail] = useState("");
  const [msg, setMsg] = useState("");
  const load = async () => setStudents(await apiRequest("/parent/students"));
  useEffect(() => { load(); }, []);

  const link = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest("/parent/link", { method: "POST", body: JSON.stringify({ student_email: email }) });
      setMsg("Consent request sent to student.");
      setEmail("");
      load();
    } catch (err: any) {
      setMsg(err.message);
    }
  };

  return (
    <div className="space-y-6 max-w-2xl">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Consent-Gated Read-Only Access</p>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">Guardian Progress View</h1>
      </div>
      <form onSubmit={link} className="zeno-card p-5 flex gap-2">
        <input className="zeno-input" type="email" required placeholder="Student email address" value={email} onChange={(e) => setEmail(e.target.value)} />
        <button className="zeno-btn-primary shrink-0">Request link</button>
      </form>
      {msg && <div className="text-xs text-zeno-accent">{msg}</div>}
      <div className="space-y-3">
        {students.map((s) => (
          <div key={s.link_id} className="zeno-card p-5 space-y-1">
            <div className="font-bold">{s.student_name} <span className="text-xs uppercase text-zeno-muted ml-2">({s.status})</span></div>
            {s.status === "active" && (
              <div className="text-xs text-zeno-muted">Goal: {s.career_goal} · Streak: {s.streak_days}d · Consistency: {s.consistency_score}%</div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
