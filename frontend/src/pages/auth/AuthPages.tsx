import React, { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowRight, Compass, Moon, Shield, Sparkles, Sun, Users } from "lucide-react";
import { apiRequest } from "../../api/client";
import { useAuth } from "../../contexts/AuthContext";
import { useTheme } from "../../contexts/ThemeContext";

function routeAfterAuth(role: string, onboarded: boolean) {
  if (role === "teacher") return "/teacher";
  if (role === "admin") return "/admin";
  if (role === "parent") return "/parent";
  return onboarded ? "/" : "/onboarding";
}

export function LoginPage() {
  const { login } = useAuth();
  const { theme, toggle } = useTheme();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [mfaRequired, setMfaRequired] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const user = await login(email, password, mfaRequired ? mfaCode : undefined);
      navigate(routeAfterAuth(user.role, user.onboarding_completed));
    } catch (err: any) {
      if (err.mfaRequired) setMfaRequired(true);
      setError(err.message || "Unable to sign in.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-zeno-bg flex flex-col lg:flex-row">
      {/* Left Brand Panel */}
      <div className="lg:w-[48%] bg-zeno-surface border-b lg:border-b-0 lg:border-r border-zeno-border p-8 lg:p-14 flex flex-col justify-between">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-xl bg-zeno-accent text-white flex items-center justify-center font-extrabold">Z</div>
            <span className="text-lg font-extrabold tracking-tight">ZENO</span>
          </div>
          <button onClick={toggle} className="p-2 rounded-xl border border-zeno-border text-zeno-muted hover:text-zeno-ink" aria-label="Toggle theme">
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>

        <div className="my-12 max-w-md space-y-6">
          <h1 className="text-3xl lg:text-4xl font-extrabold tracking-tight leading-tight">
            Your Journey. Your Intelligence. Your Future.
          </h1>
          <p className="text-zeno-muted leading-relaxed">
            Tell ZENO where you want to go — from Class 11 through higher education, competitive exams, and lifelong career transitions. ZENO maps prerequisites, plans today adaptively, verifies progress, and builds your real portfolio.
          </p>
          <div className="space-y-3 pt-2 text-sm">
            {[
              { icon: Compass, text: "Universal prerequisite-aware roadmaps across Science, Commerce, Arts, Engineering, Medical & Defence" },
              { icon: Sparkles, text: "Adaptive daily mission that learns from assessments and reschedules intelligently" },
              { icon: Users, text: "Separate workspaces for Students, Teachers, Institution Admins & Parents" },
              { icon: Shield, text: "Zero fake AI responses, strict RBAC privacy & verified provenance tags" },
            ].map(({ icon: Icon, text }) => (
              <div key={text} className="flex items-start gap-3">
                <div className="mt-0.5 rounded-lg bg-zeno-accent-soft p-1.5 text-zeno-accent">
                  <Icon className="h-4 w-4" />
                </div>
                <span className="text-zeno-muted">{text}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="text-xs text-zeno-muted">Founded by Omkar &amp; Sonal · Project ZENO</div>
      </div>

      {/* Right Form Panel */}
      <div className="flex-1 flex items-center justify-center p-6 lg:p-12">
        <div className="w-full max-w-md zeno-card p-7 sm:p-8 space-y-6">
          <div>
            <h2 className="text-2xl font-bold tracking-tight">Sign in to ZENO</h2>
            <p className="mt-1 text-sm text-zeno-muted">Continue your learning or teaching workspace.</p>
          </div>
          {error && <div className="rounded-xl border border-zeno-rose/30 bg-zeno-rose/10 px-4 py-3 text-sm text-zeno-rose">{error}</div>}
          <form onSubmit={onSubmit} className="space-y-4">
            <div>
              <label className="zeno-label">Email address</label>
              <input className="zeno-input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@institution.edu" />
            </div>
            <div>
              <div className="flex items-center justify-between">
                <label className="zeno-label">Password</label>
                <Link to="/forgot-password" className="text-xs font-medium text-zeno-accent hover:underline">Forgot password?</Link>
              </div>
              <input className="zeno-input" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" />
            </div>
            {mfaRequired && (
              <div>
                <label className="zeno-label">Authenticator or Recovery Code</label>
                <input className="zeno-input font-mono tracking-widest" required value={mfaCode} onChange={(e) => setMfaCode(e.target.value)} placeholder="123456 or ABCD-EF12" autoComplete="one-time-code" />
              </div>
            )}
            <button type="submit" disabled={busy} className="zeno-btn-primary w-full">
              {busy ? "Signing in…" : "Sign in"} <ArrowRight className="h-4 w-4" />
            </button>
          </form>
          <p className="text-center text-sm text-zeno-muted">
            New to ZENO? <Link to="/register" className="font-semibold text-zeno-accent hover:underline">Create an account</Link>
          </p>
        </div>
      </div>
    </div>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const res = await apiRequest("/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      setMessage(res.message || "If an account matches that email, reset instructions have been sent.");
    } catch (err: any) {
      setError(err.message || "Unable to process request.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-zeno-bg flex items-center justify-center p-6">
      <div className="w-full max-w-md zeno-card p-7 sm:p-8 space-y-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Reset your password</h1>
          <p className="mt-1 text-sm text-zeno-muted">Enter your registered email address to receive a single-use password reset link.</p>
        </div>
        {error && <div className="rounded-xl border border-zeno-rose/30 bg-zeno-rose/10 px-4 py-3 text-sm text-zeno-rose">{error}</div>}
        {message && <div className="rounded-xl border border-zeno-emerald/30 bg-zeno-emerald/10 px-4 py-3 text-sm text-zeno-emerald">{message}</div>}
        <form onSubmit={onSubmit} className="space-y-4">
          <div>
            <label className="zeno-label">Email address</label>
            <input className="zeno-input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@institution.edu" />
          </div>
          <button type="submit" disabled={busy} className="zeno-btn-primary w-full">
            {busy ? "Sending…" : "Send reset link"}
          </button>
        </form>
        <p className="text-center text-sm text-zeno-muted">
          <Link to="/login" className="font-semibold text-zeno-accent hover:underline">Back to sign in</Link>
        </p>
      </div>
    </div>
  );
}

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const token = params.get("token") || "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => () => {
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
  }, []);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setMessage("");
    if (!token) {
      setError("Reset token is missing from the link.");
      return;
    }
    if (password !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token, new_password: password }),
      });
      setMessage(res.message || "Your password has been updated.");
      timerRef.current = window.setTimeout(() => navigate("/login"), 1200);
    } catch (err: any) {
      setError(err.message || "Unable to reset password.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-zeno-bg flex items-center justify-center p-6">
      <div className="w-full max-w-md zeno-card p-7 sm:p-8 space-y-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Choose a new password</h1>
          <p className="mt-1 text-sm text-zeno-muted">All existing sessions will be signed out after your password changes.</p>
        </div>
        {error && <div className="rounded-xl border border-zeno-rose/30 bg-zeno-rose/10 px-4 py-3 text-sm text-zeno-rose">{error}</div>}
        {message && <div className="rounded-xl border border-zeno-emerald/30 bg-zeno-emerald/10 px-4 py-3 text-sm text-zeno-emerald">{message}</div>}
        <form onSubmit={onSubmit} className="space-y-4">
          <div>
            <label className="zeno-label">New password (min 8 chars)</label>
            <input className="zeno-input" type="password" minLength={8} required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" />
          </div>
          <div>
            <label className="zeno-label">Confirm new password</label>
            <input className="zeno-input" type="password" minLength={8} required value={confirm} onChange={(e) => setConfirm(e.target.value)} placeholder="••••••••" />
          </div>
          <button type="submit" disabled={busy} className="zeno-btn-primary w-full">
            {busy ? "Updating…" : "Update password"}
          </button>
        </form>
        <p className="text-center text-sm text-zeno-muted">
          <Link to="/login" className="font-semibold text-zeno-accent hover:underline">Back to sign in</Link>
        </p>
      </div>
    </div>
  );
}

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    password: "",
    role: "student",
    country: "India",
    age: "",
    institution_name: "",
    accept_terms: true,
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const user = await register({
        ...form,
        age: form.age ? Number(form.age) : null,
      });
      navigate(routeAfterAuth(user.role, user.onboarding_completed));
    } catch (err: any) {
      setError(err.message || "Registration failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-zeno-bg flex items-center justify-center p-6">
      <div className="w-full max-w-lg zeno-card p-7 sm:p-8 space-y-6">
        <div className="flex items-center gap-2.5">
          <div className="h-8 w-8 rounded-lg bg-zeno-accent text-white flex items-center justify-center font-extrabold text-sm">Z</div>
          <span className="font-extrabold tracking-tight">ZENO</span>
        </div>
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Create your account</h1>
          <p className="mt-1 text-sm text-zeno-muted">Choose your account role. Workspaces are strictly separated by role and permissions.</p>
        </div>
        {error && <div className="rounded-xl border border-zeno-rose/30 bg-zeno-rose/10 px-4 py-3 text-sm text-zeno-rose">{error}</div>}
        <form onSubmit={onSubmit} className="space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {(["student", "teacher", "parent", "admin"] as const).map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => setForm({ ...form, role: r })}
                className={`rounded-xl border px-3 py-2 text-xs font-semibold capitalize transition ${
                  form.role === r ? "border-zeno-accent bg-zeno-accent-soft text-zeno-accent" : "border-zeno-border text-zeno-muted hover:bg-zeno-elevated"
                }`}
              >
                {r}
              </button>
            ))}
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className="zeno-label">Full name</label>
              <input className="zeno-input" required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} placeholder="Your name" />
            </div>
            <div>
              <label className="zeno-label">Email</label>
              <input className="zeno-input" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="you@example.com" />
            </div>
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className="zeno-label">Password (min 8 chars)</label>
              <input className="zeno-input" type="password" minLength={8} required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} placeholder="••••••••" />
            </div>
            <div>
              <label className="zeno-label">Country</label>
              <input className="zeno-input" value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value })} />
            </div>
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className="zeno-label">Institution (optional)</label>
              <input className="zeno-input" value={form.institution_name} onChange={(e) => setForm({ ...form, institution_name: e.target.value })} placeholder="School / College / University" />
            </div>
            <div>
              <label className="zeno-label">Age (optional, minor safety)</label>
              <input className="zeno-input" type="number" min={10} max={100} value={form.age} onChange={(e) => setForm({ ...form, age: e.target.value })} placeholder="e.g. 17" />
            </div>
          </div>
          <label className="flex items-start gap-2.5 text-xs text-zeno-muted">
            <input type="checkbox" checked={form.accept_terms} onChange={(e) => setForm({ ...form, accept_terms: e.target.checked })} className="mt-0.5 rounded" />
            <span>I accept the privacy notice and understand educational records are protected with role-based access and DPDP-aligned consent controls.</span>
          </label>
          <button type="submit" disabled={busy} className="zeno-btn-primary w-full">
            {busy ? "Creating account…" : "Create account"}
          </button>
        </form>
        <p className="text-center text-sm text-zeno-muted">
          Already registered? <Link to="/login" className="font-semibold text-zeno-accent hover:underline">Sign in</Link>
        </p>
      </div>
    </div>
  );
}

export function StudentOnboardingPage() {
  const { user, refreshUser } = useAuth();
  const navigate = useNavigate();
  const [step, setStep] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [domains, setDomains] = useState<any[]>([]);
  const [form, setForm] = useState({
    education_level: user?.profile?.education_level || "undergraduate",
    board_or_university: user?.profile?.board_or_university || "",
    current_year_or_class: user?.profile?.current_year_or_class || "",
    stream_or_department: user?.profile?.stream_or_department || "",
    domain_code: user?.profile?.domain_code || "school",
    career_ambition: user?.profile?.career_ambition || "",
    daily_study_minutes: user?.profile?.daily_study_minutes || 120,
    subjects: (user?.profile?.subjects || []).join(", "),
    existing_skills: (user?.profile?.existing_skills || []).join(", "),
    exam_targets: (user?.profile?.exam_targets || []).join(", "),
  });

  useEffect(() => {
    apiRequest("/careers/domains")
      .then((rows) => {
        if (Array.isArray(rows) && rows.length) setDomains(rows);
      })
      .catch(() => {});
  }, []);

  const selectedDomain = domains.find((d) => d.code === form.domain_code);
  const suggestedSubjects: string[] = selectedDomain?.systems?.[0]?.typical_subjects?.slice(0, 8) || [];
  const suggestedStreams: string[] = selectedDomain?.systems?.flatMap((s: any) => s.streams_or_branches || []).slice(0, 10) || [];

  const ambitionPlaceholder =
    form.domain_code === "teacher_education"
      ? 'e.g. "B.Ed secondary teacher", "D.El.Ed primary teacher", "NTT nursery educator", "M.Ed"'
      : form.domain_code === "medical"
      ? 'e.g. "Doctor (MBBS)", "B.Sc. Nursing", "B.Pharm", "Physiotherapy (BPT)"'
      : form.domain_code === "law"
      ? 'e.g. "Corporate Lawyer (CLAT / LL.B)", "Judicial Services (PCS-J)"'
      : form.domain_code === "management"
      ? 'e.g. "MBA (CAT / GMAT)", "Product Manager", "Business Analyst"'
      : 'e.g. "AI engineer", "IAS officer", "B.Ed teacher", "Doctor", "Chartered Accountant"';

  const finish = async () => {
    setBusy(true);
    setError("");
    try {
      await apiRequest("/auth/onboarding/student", {
        method: "PUT",
        body: JSON.stringify({
          ...form,
          daily_study_minutes: Number(form.daily_study_minutes) || 120,
          subjects: form.subjects.split(",").map((s: string) => s.trim()).filter(Boolean),
          existing_skills: form.existing_skills.split(",").map((s: string) => s.trim()).filter(Boolean),
          exam_targets: form.exam_targets.split(",").map((s: string) => s.trim()).filter(Boolean),
        }),
      });
      await refreshUser();
      navigate(form.career_ambition ? "/roadmap" : "/");
    } catch (err: any) {
      setError(err.message || "Could not save profile.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-zeno-bg flex items-center justify-center p-6">
      <div className="w-full max-w-2xl zeno-card p-8 space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Step {step} of 2</div>
            <h1 className="text-2xl font-bold tracking-tight mt-1">Let&apos;s tailor your journey</h1>
          </div>
          <button onClick={() => navigate("/")} className="text-xs font-medium text-zeno-muted hover:text-zeno-ink">Skip for now</button>
        </div>
        {error && <div className="rounded-xl border border-zeno-rose/30 bg-zeno-rose/10 px-4 py-3 text-sm text-zeno-rose">{error}</div>}
        {step === 1 ? (
          <div className="space-y-4">
            <div>
              <label className="zeno-label">Current education level</label>
              <select className="zeno-input" value={form.education_level} onChange={(e) => setForm({ ...form, education_level: e.target.value })}>
                <option value="class_1_5">Primary School (Classes 1–5 / PYP / K–5)</option>
                <option value="class_6_8">Middle School (Classes 6–8 / MYP / KS3)</option>
                <option value="class_9_10">Secondary School (Classes 9–10 / IGCSE / GCSE)</option>
                <option value="class_11">Senior Secondary — Class 11 / AS / Grade 11</option>
                <option value="class_12">Senior Secondary — Class 12 / A-Level / IB DP / AP</option>
                <option value="diploma_deled_ntt">Teacher Diploma (D.El.Ed / BTC / JBT / NTT / D.PSE)</option>
                <option value="bed_med_itep">Teacher Degree (B.Ed / M.Ed / 4-Year ITEP / Special Ed)</option>
                <option value="undergraduate">Undergraduate (B.A. / B.Sc. / B.Com / B.Tech / MBBS / LL.B / BBA / Nursing)</option>
                <option value="postgraduate">Postgraduate / Research (M.A. / M.Sc. / M.Com / M.Tech / MBA / LL.M / PhD)</option>
                <option value="vocational_iti">Vocational / Polytechnic / ITI / NSQF Apprenticeship</option>
                <option value="professional">Working Professional / Competitive Exam / Career Transition</option>
              </select>
            </div>
            <div>
              <label className="zeno-label">Primary education domain</label>
              <select className="zeno-input" value={form.domain_code} onChange={(e) => setForm({ ...form, domain_code: e.target.value })}>
                {domains.length > 0 ? (
                  domains.map((d) => (
                    <option key={d.code} value={d.code}>{d.name}</option>
                  ))
                ) : (
                  <>
                    <option value="school">School Education (Classes 1–12 &amp; Global K–12)</option>
                    <option value="arts_humanities">Arts, Humanities &amp; Social Sciences</option>
                    <option value="science">Pure &amp; Applied Sciences</option>
                    <option value="commerce">Commerce, Economics &amp; Accounting</option>
                    <option value="engineering">Engineering &amp; Technology (All Branches)</option>
                    <option value="medical">Medical &amp; Allied Healthcare</option>
                    <option value="teacher_education">Teacher Education &amp; Pedagogy (NTT / D.El.Ed / B.Ed / M.Ed / ITEP)</option>
                    <option value="law">Law &amp; Legal Studies</option>
                    <option value="management">Management, Business &amp; Hospitality</option>
                    <option value="professional">Professional Qualifications &amp; Finance</option>
                    <option value="defence_govt">Government Examinations &amp; Defence Careers</option>
                    <option value="higher_ed">Higher Education &amp; Research</option>
                    <option value="vocational">Vocational, Trades &amp; Skill Education</option>
                    <option value="international">International Universities &amp; Global Certifications</option>
                    <option value="working_prof">Working Professionals &amp; Lifelong Learning</option>
                  </>
                )}
              </select>
            </div>
            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label className="zeno-label">Board / University / Regulatory Body</label>
                <input className="zeno-input" value={form.board_or_university} onChange={(e) => setForm({ ...form, board_or_university: e.target.value })} placeholder="CBSE, IB, NCTE, SCERT, NMC, State Univ…" />
              </div>
              <div>
                <label className="zeno-label">Class / Year / Stream / Branch</label>
                <input className="zeno-input" value={form.stream_or_department} onChange={(e) => setForm({ ...form, stream_or_department: e.target.value })} placeholder={suggestedStreams[0] || "e.g. D.El.Ed Yr 1 / B.Ed Science / CSE Sem 4"} />
              </div>
            </div>
            {suggestedStreams.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {suggestedStreams.map((st) => (
                  <button
                    key={st}
                    type="button"
                    onClick={() => setForm({ ...form, stream_or_department: st })}
                    className="rounded-full bg-zeno-elevated px-2.5 py-1 text-[10px] font-medium text-zeno-muted hover:text-zeno-accent"
                  >
                    + {st}
                  </button>
                ))}
              </div>
            )}
            <button onClick={() => setStep(2)} className="zeno-btn-primary w-full">Continue <ArrowRight className="h-4 w-4" /></button>
          </div>
        ) : (
          <div className="space-y-4">
            <div>
              <label className="zeno-label">Where do you want to go? (Career ambition)</label>
              <input className="zeno-input" value={form.career_ambition} onChange={(e) => setForm({ ...form, career_ambition: e.target.value })} placeholder={ambitionPlaceholder} />
            </div>
            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label className="zeno-label">Available study time / day (minutes)</label>
                <input className="zeno-input" type="number" min={15} max={720} value={form.daily_study_minutes} onChange={(e) => setForm({ ...form, daily_study_minutes: Number(e.target.value) })} />
              </div>
              <div>
                <label className="zeno-label">Target exams (comma separated)</label>
                <input className="zeno-input" value={form.exam_targets} onChange={(e) => setForm({ ...form, exam_targets: e.target.value })} placeholder={form.domain_code === "teacher_education" ? "CTET, UPTET, KVS, DSSSB, UGC-NET…" : "NEET, GATE, UPSC, CAT, CLAT, CA…"} />
              </div>
            </div>
            <div>
              <label className="zeno-label">Current subjects (comma separated)</label>
              <input className="zeno-input" value={form.subjects} onChange={(e) => setForm({ ...form, subjects: e.target.value })} placeholder={suggestedSubjects.slice(0, 4).join(", ") || "e.g. Pedagogy, Psychology, Biology, Polity…"} />
              {suggestedSubjects.length > 0 && (
                <div className="flex flex-wrap gap-1.5 mt-2">
                  {suggestedSubjects.map((subj) => (
                    <button
                      key={subj}
                      type="button"
                      onClick={() => {
                        const existing = form.subjects.split(",").map((s: string) => s.trim()).filter(Boolean);
                        if (!existing.includes(subj)) {
                          setForm({ ...form, subjects: [...existing, subj].join(", ") });
                        }
                      }}
                      className="rounded-full bg-zeno-elevated px-2.5 py-0.5 text-[10px] font-medium text-zeno-muted hover:text-zeno-accent"
                    >
                      + {subj}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div>
              <label className="zeno-label">Existing skills or certifications (comma separated)</label>
              <input className="zeno-input" value={form.existing_skills} onChange={(e) => setForm({ ...form, existing_skills: e.target.value })} placeholder="Lesson planning, Micro-teaching, Python, Accounting…" />
            </div>
            <div className="flex gap-3">
              <button onClick={() => setStep(1)} className="zeno-btn-secondary flex-1">Back</button>
              <button onClick={finish} disabled={busy} className="zeno-btn-primary flex-[2]">
                {busy ? "Saving…" : "Launch my ZENO workspace"}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
