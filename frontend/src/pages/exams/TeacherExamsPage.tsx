import React, { useEffect, useState } from "react";
import { Download, Eye, EyeOff, Plus, ShieldAlert, Sparkles, Trash2 } from "lucide-react";
import { apiRequest, downloadWithAuth } from "../../api/client";

export function TeacherExamsPage() {
  const [classes, setClasses] = useState<any[]>([]);
  const [bank, setBank] = useState<any[]>([]);
  const [exams, setExams] = useState<any[]>([]);
  const [results, setResults] = useState<any>(null);
  const [violations, setViolations] = useState<any[] | null>(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const [qForm, setQForm] = useState({
    subject: "",
    topic: "",
    difficulty: "medium",
    question_type: "mcq",
    prompt: "",
    opt0: "",
    opt1: "",
    opt2: "",
    opt3: "",
    correct_answer: "0",
    marks: 1,
    explanation: "",
  });

  const [aiForm, setAiForm] = useState({
    subject: "",
    topic: "",
    difficulty: "medium",
    question_count: 10,
    exam_format: "mixed",
  });
  const [aiDrafts, setAiDrafts] = useState<any[]>([]);
  const [aiBusy, setAiBusy] = useState(false);

  const [exForm, setExForm] = useState({
    classroom_id: "",
    title: "",
    subject: "",
    topic: "",
    duration_minutes: 60,
    passing_marks: 40,
    negative_marking: 0,
    max_violations: 3,
    auto_submit_on_limit: false,
    fullscreen: true,
    tab_visibility: true,
    block_copy_paste: true,
    camera_optional: true,
    require_camera: false,
    results_published: true,
    show_explanations: true,
    instructions: "",
  });

  const loadAll = async () => {
    const [cls, b, ex] = await Promise.all([
      apiRequest("/teacher/classrooms"),
      apiRequest("/exams/question-bank"),
      apiRequest("/exams/available"),
    ]);
    setClasses(cls);
    setBank(b);
    setExams(ex);
    if (cls.length && !exForm.classroom_id) {
      setExForm((p) => ({ ...p, classroom_id: cls[0].id, subject: p.subject || cls[0].subject }));
    }
  };

  useEffect(() => {
    loadAll().catch((e) => setErr(e.message));
  }, []);

  const addQuestion = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    try {
      const options = ["mcq", "multi_select"].includes(qForm.question_type)
        ? [qForm.opt0, qForm.opt1, qForm.opt2, qForm.opt3].filter(Boolean)
        : qForm.question_type === "true_false"
        ? ["True", "False"]
        : [];
      await apiRequest("/exams/question-bank", {
        method: "POST",
        body: JSON.stringify({
          subject: qForm.subject,
          topic: qForm.topic,
          difficulty: qForm.difficulty,
          question_type: qForm.question_type,
          prompt: qForm.prompt,
          options,
          correct_answer: ["mcq", "true_false"].includes(qForm.question_type) ? Number(qForm.correct_answer) : qForm.correct_answer,
          marks: Number(qForm.marks) || 1,
          explanation: qForm.explanation,
        }),
      });
      setQForm({ ...qForm, prompt: "", opt0: "", opt1: "", opt2: "", opt3: "", explanation: "" });
      setMsg("Question added to reusable bank.");
      loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const generateAiDrafts = async (e: React.FormEvent) => {
    e.preventDefault();
    setAiBusy(true);
    setErr("");
    try {
      const res = await apiRequest("/exams/question-bank/generate", {
        method: "POST",
        body: JSON.stringify(aiForm),
      });
      setAiDrafts(res.draft_questions || []);
      setMsg(`Generated ${res.draft_questions?.length || 0} draft(s) via ${res.provider}/${res.model}. Review before approving.`);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setAiBusy(false);
    }
  };

  const approveDrafts = async () => {
    const payload = aiDrafts.map((q) => ({
      subject: aiForm.subject || q.subject || "General",
      topic: q.topic || aiForm.topic,
      difficulty: q.difficulty || "medium",
      question_type: q.question_type || "mcq",
      prompt: q.prompt,
      options: q.options || [],
      correct_answer: q.correct_answer ?? 0,
      explanation: q.explanation || "",
      marks: q.marks || 1,
    }));
    const res = await apiRequest("/exams/question-bank/import", {
      method: "POST",
      body: JSON.stringify({ questions: payload }),
    });
    setAiDrafts([]);
    setMsg(`Approved and imported ${res.imported_count} question(s) into Question Bank.`);
    loadAll();
  };

  const publishExam = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!bank.length) {
      setErr("Add at least one question to the Question Bank before publishing.");
      return;
    }
    try {
      const res = await apiRequest("/exams", {
        method: "POST",
        body: JSON.stringify({
          ...exForm,
          duration_minutes: Number(exForm.duration_minutes) || 60,
          passing_marks: Number(exForm.passing_marks) || 0,
          negative_marking: Number(exForm.negative_marking) || 0,
          max_violations: Number(exForm.max_violations) || 3,
          question_ids: bank.map((q) => q.id),
        }),
      });
      setExForm({ ...exForm, title: "", topic: "", instructions: "" });
      setMsg(`Published CBT Exam "${res.title}" (${res.question_count} Qs, ${res.duration_minutes} min).`);
      loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const togglePublish = async (ex: any) => {
    await apiRequest(`/exams/${ex.id}/publish-results?published=${!ex.results_published}`, { method: "POST" });
    setMsg(`Results ${!ex.results_published ? "published" : "hidden"} for "${ex.title}".`);
    loadAll();
    if (results?.exam_id === ex.id) {
      setResults(await apiRequest(`/exams/${ex.id}/results`));
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Teacher Examination Management</p>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">CBT Examinations &amp; Question Bank</h1>
      </div>
      {err && <div className="rounded-xl border border-zeno-rose/30 bg-zeno-rose/10 px-4 py-3 text-xs text-zeno-rose">{err}</div>}
      {msg && <div className="rounded-xl border border-zeno-teal/30 bg-zeno-teal/10 px-4 py-3 text-xs text-zeno-teal">{msg}</div>}

      <div className="grid lg:grid-cols-2 gap-6">
        {/* Manual Question Bank Entry */}
        <form onSubmit={addQuestion} className="zeno-card p-5 space-y-3">
          <h2 className="font-bold text-sm flex items-center gap-2"><Plus className="h-4 w-4 text-zeno-accent" /> Add Question to Reusable Bank ({bank.length})</h2>
          <div className="grid grid-cols-3 gap-2">
            <input className="zeno-input text-xs" required placeholder="Subject *" value={qForm.subject} onChange={(e) => setQForm({ ...qForm, subject: e.target.value })} />
            <input className="zeno-input text-xs" placeholder="Topic" value={qForm.topic} onChange={(e) => setQForm({ ...qForm, topic: e.target.value })} />
            <select className="zeno-input text-xs" value={qForm.question_type} onChange={(e) => setQForm({ ...qForm, question_type: e.target.value })}>
              <option value="mcq">MCQ</option>
              <option value="multi_select">Multi-Select</option>
              <option value="true_false">True/False</option>
              <option value="numerical">Numerical</option>
              <option value="short_answer">Short Answer</option>
              <option value="long_answer">Long Answer</option>
              <option value="coding">Coding</option>
              <option value="case_study">Case Study</option>
            </select>
          </div>
          <textarea className="zeno-input text-xs min-h-[64px]" required placeholder="Question statement *" value={qForm.prompt} onChange={(e) => setQForm({ ...qForm, prompt: e.target.value })} />
          {["mcq", "multi_select"].includes(qForm.question_type) && (
            <div className="grid grid-cols-2 gap-2">
              <input className="zeno-input text-xs" required placeholder="Option A *" value={qForm.opt0} onChange={(e) => setQForm({ ...qForm, opt0: e.target.value })} />
              <input className="zeno-input text-xs" required placeholder="Option B *" value={qForm.opt1} onChange={(e) => setQForm({ ...qForm, opt1: e.target.value })} />
              <input className="zeno-input text-xs" placeholder="Option C" value={qForm.opt2} onChange={(e) => setQForm({ ...qForm, opt2: e.target.value })} />
              <input className="zeno-input text-xs" placeholder="Option D" value={qForm.opt3} onChange={(e) => setQForm({ ...qForm, opt3: e.target.value })} />
            </div>
          )}
          <div className="grid grid-cols-3 gap-2">
            <input className="zeno-input text-xs" placeholder="Correct idx/val" value={qForm.correct_answer} onChange={(e) => setQForm({ ...qForm, correct_answer: e.target.value })} />
            <select className="zeno-input text-xs" value={qForm.difficulty} onChange={(e) => setQForm({ ...qForm, difficulty: e.target.value })}>
              <option value="easy">Easy</option>
              <option value="medium">Medium</option>
              <option value="hard">Hard</option>
            </select>
            <input className="zeno-input text-xs" type="number" step="0.5" min={0.5} value={qForm.marks} onChange={(e) => setQForm({ ...qForm, marks: Number(e.target.value) })} />
          </div>
          <input className="zeno-input text-xs" placeholder="Explanation (shown after exam)" value={qForm.explanation} onChange={(e) => setQForm({ ...qForm, explanation: e.target.value })} />
          <button type="submit" className="zeno-btn-primary w-full py-2 text-xs">Save to Question Bank</button>
        </form>

        {/* AI Question Draft Generator */}
        <div className="zeno-card p-5 space-y-3">
          <h2 className="font-bold text-sm flex items-center gap-2"><Sparkles className="h-4 w-4 text-zeno-accent" /> AI-Assisted Question Generator (Draft Review)</h2>
          <p className="text-[11px] text-zeno-muted">AI-generated questions remain drafts until you explicitly review and approve them.</p>
          <form onSubmit={generateAiDrafts} className="grid sm:grid-cols-2 gap-2">
            <input className="zeno-input text-xs" required placeholder="Subject *" value={aiForm.subject} onChange={(e) => setAiForm({ ...aiForm, subject: e.target.value })} />
            <input className="zeno-input text-xs" required placeholder="Topic *" value={aiForm.topic} onChange={(e) => setAiForm({ ...aiForm, topic: e.target.value })} />
            <input className="zeno-input text-xs" type="number" min={1} max={100} value={aiForm.question_count} onChange={(e) => setAiForm({ ...aiForm, question_count: Number(e.target.value) })} />
            <select className="zeno-input text-xs" value={aiForm.exam_format} onChange={(e) => setAiForm({ ...aiForm, exam_format: e.target.value })}>
              <option value="mixed">Mixed Format</option>
              <option value="mcq">MCQ</option>
              <option value="true_false">True/False</option>
              <option value="numerical">Numerical</option>
              <option value="short_answer">Short Answer</option>
            </select>
            <button type="submit" disabled={aiBusy} className="zeno-btn-primary sm:col-span-2 py-2 text-xs">
              {aiBusy ? "Generating drafts…" : "Generate AI Draft Questions"}
            </button>
          </form>
          {aiDrafts.length > 0 && (
            <div className="space-y-2">
              <div className="max-h-48 overflow-y-auto space-y-1.5 text-xs">
                {aiDrafts.map((d, i) => (
                  <div key={i} className="rounded-lg bg-zeno-elevated p-2.5 flex justify-between gap-2">
                    <span><strong>{i + 1}.</strong> [{d.question_type}] {d.prompt}</span>
                    <button type="button" onClick={() => setAiDrafts((prev) => prev.filter((_, idx) => idx !== i))} className="text-zeno-rose shrink-0"><Trash2 className="h-3.5 w-3.5" /></button>
                  </div>
                ))}
              </div>
              <button onClick={approveDrafts} className="zeno-btn-primary w-full py-2 text-xs">Approve &amp; Save {aiDrafts.length} Drafts to Bank</button>
            </div>
          )}
        </div>
      </div>

      {/* Create & Schedule Timed CBT Exam */}
      <form onSubmit={publishExam} className="zeno-card p-6 space-y-4">
        <h2 className="font-bold text-base">Schedule Institutional CBT Exam (uses all {bank.length} approved bank question(s))</h2>
        <div className="grid sm:grid-cols-3 gap-3">
          <select className="zeno-input text-xs" required value={exForm.classroom_id} onChange={(e) => setExForm({ ...exForm, classroom_id: e.target.value })}>
            <option value="">Select classroom *</option>
            {classes.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.subject})</option>)}
          </select>
          <input className="zeno-input text-xs sm:col-span-2" required placeholder="Examination Title *" value={exForm.title} onChange={(e) => setExForm({ ...exForm, title: e.target.value })} />
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div><label className="zeno-label">Duration (min) *</label><input className="zeno-input" type="number" min={5} max={360} required value={exForm.duration_minutes} onChange={(e) => setExForm({ ...exForm, duration_minutes: Number(e.target.value) })} /></div>
          <div><label className="zeno-label">Negative Marking</label><input className="zeno-input" type="number" step="0.25" min={0} value={exForm.negative_marking} onChange={(e) => setExForm({ ...exForm, negative_marking: Number(e.target.value) })} /></div>
          <div><label className="zeno-label">Max Violations</label><input className="zeno-input" type="number" min={1} max={20} value={exForm.max_violations} onChange={(e) => setExForm({ ...exForm, max_violations: Number(e.target.value) })} /></div>
          <div><label className="zeno-label">Passing Marks</label><input className="zeno-input" type="number" min={0} value={exForm.passing_marks} onChange={(e) => setExForm({ ...exForm, passing_marks: Number(e.target.value) })} /></div>
        </div>
        <div className="flex flex-wrap gap-4 text-xs">
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={exForm.fullscreen} onChange={(e) => setExForm({ ...exForm, fullscreen: e.target.checked })} /> Fullscreen required</label>
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={exForm.tab_visibility} onChange={(e) => setExForm({ ...exForm, tab_visibility: e.target.checked })} /> Tab-switch detection</label>
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={exForm.auto_submit_on_limit} onChange={(e) => setExForm({ ...exForm, auto_submit_on_limit: e.target.checked })} /> Auto-submit on violation limit</label>
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={exForm.block_copy_paste} onChange={(e) => setExForm({ ...exForm, block_copy_paste: e.target.checked })} /> Copy/paste guard</label>
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={exForm.camera_optional} onChange={(e) => setExForm({ ...exForm, camera_optional: e.target.checked })} /> Optional webcam</label>
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={exForm.results_published} onChange={(e) => setExForm({ ...exForm, results_published: e.target.checked })} /> Auto-publish results</label>
        </div>
        <button type="submit" className="zeno-btn-primary w-full py-2.5 text-xs">Publish Institutional CBT Examination</button>
      </form>

      {/* Published Exams & Reporting */}
      <div className="zeno-card p-5 space-y-4">
        <h2 className="font-bold text-sm">Published Examinations &amp; Reports ({exams.length})</h2>
        {exams.length === 0 ? (
          <p className="text-xs text-zeno-muted">No examinations published yet.</p>
        ) : (
          <div className="space-y-2.5">
            {exams.map((ex) => (
              <div key={ex.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-zeno-border pb-2.5 text-xs">
                <div>
                  <div className="font-bold text-sm">{ex.title}</div>
                  <div className="text-zeno-muted">{ex.subject} · {ex.question_count} Qs · {ex.duration_minutes} min · {ex.total_marks} marks</div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button onClick={() => togglePublish(ex)} className="zeno-btn-secondary py-1 px-2.5 text-xs">
                    {ex.results_published ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                    {ex.results_published ? "Hide Results" : "Publish Results"}
                  </button>
                  <button onClick={async () => { setResults(await apiRequest(`/exams/${ex.id}/results`)); setViolations(null); }} className="zeno-btn-primary py-1 px-2.5 text-xs">Results</button>
                  <button onClick={() => downloadWithAuth(`/exams/${ex.id}/report.csv`, `exam-report-${ex.id.slice(0, 8)}.csv`)} className="zeno-btn-secondary py-1 px-2.5 text-xs">
                    <Download className="h-3.5 w-3.5" /> CSV
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {results && (
          <div className="rounded-xl bg-zeno-elevated p-4 space-y-2 text-xs">
            <div className="font-bold text-sm">{results.title} — Attempts: {results.attempts_count} · Average: {results.average_percentage}% · Flagged: {results.flagged_attempts}</div>
            {results.results.map((r: any) => (
              <div key={r.attempt_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-zeno-border pb-1.5">
                <span><strong>{r.student_name}</strong> ({r.student_zeno_id}) · {r.status}</span>
                <div className="flex items-center gap-3">
                  <span>{r.score} ({r.percentage}%) · Violations: {r.violation_count}</span>
                  <button
                    onClick={async () => setViolations(await apiRequest(`/exams/${results.exam_id}/attempts/${r.attempt_id}/violations`))}
                    className="text-zeno-amber font-semibold inline-flex items-center gap-1"
                  >
                    <ShieldAlert className="h-3 w-3" /> Log
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {violations && (
          <div className="rounded-xl border border-zeno-amber/30 bg-zeno-amber/10 p-4 text-xs space-y-1">
            <div className="font-bold text-zeno-amber">Security Event Log ({violations.length})</div>
            {violations.map((v, i) => (
              <div key={i} className="font-mono text-[11px]">
                {new Date(v.created_at).toLocaleTimeString()} · [{v.severity}] {v.event_type} — {v.details}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
