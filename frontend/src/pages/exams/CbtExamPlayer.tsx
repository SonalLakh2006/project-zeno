import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Camera,
  CameraOff,
  CheckCircle2,
  Clock,
  Flag,
  LayoutGrid,
  Maximize,
  ShieldAlert,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { apiRequest } from "../../api/client";
import { useAuth } from "../../contexts/AuthContext";

function formatHMS(totalSec: number): string {
  const s = Math.max(0, Math.floor(totalSec));
  const hh = Math.floor(s / 3600);
  const mm = Math.floor((s % 3600) / 60);
  const ss = s % 60;
  return `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}`;
}

function isAnsweredValue(val: any): boolean {
  if (val === undefined || val === null) return false;
  if (typeof val === "string") return val.trim().length > 0;
  if (Array.isArray(val)) return val.length > 0;
  return true;
}

type Stage = "loading" | "instructions" | "active" | "submitting" | "result" | "error";

export function CbtExamPlayer() {
  const { kind, examId } = useParams<{ kind: string; examId: string }>();
  const isSelf = kind === "self";
  const navigate = useNavigate();
  const { user } = useAuth();

  const [stage, setStage] = useState<Stage>("loading");
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<any>(null);
  const [acknowledged, setAcknowledged] = useState(false);

  // Active session state
  const [session, setSession] = useState<any>(null);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [answers, setAnswers] = useState<Record<string, any>>({});
  const [visitedIds, setVisitedIds] = useState<string[]>([]);
  const [reviewIds, setReviewIds] = useState<string[]>([]);
  const [qTimes, setQTimes] = useState<Record<string, number>>({});
  const [remainingSec, setRemainingSec] = useState(0);
  const [saveState, setSaveState] = useState<"saved" | "saving" | "offline">("saved");
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [showSubmitModal, setShowSubmitModal] = useState(false);
  const [timeWarning, setTimeWarning] = useState("");
  const [securityBanner, setSecurityBanner] = useState("");
  const [violationCount, setViolationCount] = useState(0);

  // Optional camera monitoring state
  const [cameraConsent, setCameraConsent] = useState(false);
  const [cameraStatus, setCameraStatus] = useState<"off" | "active" | "denied" | "error">("off");
  const [faceDetectorSupported, setFaceDetectorSupported] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const serverOffsetRef = useRef<number>(0); // server_now - client_now (ms)
  const expiresAtMsRef = useRef<number>(0);
  const submittingRef = useRef(false);
  const warnedRef = useRef<{ m15: boolean; m5: boolean; m1: boolean }>({ m15: false, m5: false, m1: false });

  // Result state
  const [result, setResult] = useState<any>(null);
  const [aiAnalysis, setAiAnalysis] = useState<any>(null);
  const [aiBusy, setAiBusy] = useState(false);

  const apiPrefix = isSelf ? "/exams/self" : "/exams";

  const stopCamera = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setCameraStatus("off");
  }, []);

  const requestCamera = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraStatus("error");
      setSecurityBanner("Camera API is unavailable in this browser.");
      return false;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { width: 320, height: 240 }, audio: false });
      streamRef.current = stream;
      if (videoRef.current) videoRef.current.srcObject = stream;
      setCameraStatus("active");
      setFaceDetectorSupported(typeof (window as any).FaceDetector === "function");
      stream.getVideoTracks()[0]?.addEventListener("ended", () => {
        setCameraStatus("error");
        setSecurityBanner("Camera disconnected during examination.");
      });
      return true;
    } catch {
      setCameraStatus("denied");
      setSecurityBanner("Camera permission denied or device unavailable. You may continue unless your exam requires a camera.");
      return false;
    }
  }, []);

  useEffect(() => {
    if (cameraStatus === "active" && videoRef.current && streamRef.current) {
      videoRef.current.srcObject = streamRef.current;
    }
  }, [cameraStatus, stage]);

  useEffect(() => () => stopCamera(), [stopCamera]);

  // Initial load: preview exam metadata & detect if an attempt is already in progress (auto-restore on refresh!)
  useEffect(() => {
    let mounted = true;
    const init = async () => {
      try {
        if (isSelf) {
          const prev = await apiRequest(`/exams/self/${examId}`);
          if (!mounted) return;
          setPreview(prev);
          setStage("instructions");
        } else {
          const list = await apiRequest("/exams/available");
          const found = list.find((e: any) => e.id === examId);
          if (!found) throw new Error("Examination not found or you are not enrolled.");
          if (!mounted) return;
          setPreview({ ...found, kind: "teacher" });
          if (found.my_attempt_status === "in_progress") {
            // Auto-resume existing server-authoritative attempt immediately on refresh!
            const sess = await apiRequest(`/exams/${examId}/start`, {
              method: "POST",
              body: JSON.stringify({ acknowledged_integrity: true }),
            });
            if (sess.status === "in_progress") {
              hydrateSession(sess);
            } else {
              const res = await apiRequest(`/exams/attempts/${sess.attempt_id}/result`);
              setResult(res);
              setAiAnalysis(res.ai_analysis?.available ? res.ai_analysis : null);
              setStage("result");
            }
          } else if (found.my_attempt_status && found.my_attempt_status !== "in_progress") {
            const res = await apiRequest(`/exams/attempts/${found.my_attempt_id}/result`);
            setResult(res);
            setAiAnalysis(res.ai_analysis?.available ? res.ai_analysis : null);
            setStage("result");
          } else {
            setStage("instructions");
          }
        }
      } catch (err: any) {
        if (mounted) {
          setError(err.message || "Unable to load examination.");
          setStage("error");
        }
      }
    };
    init();
    return () => { mounted = false; };
  }, [examId, isSelf]);

  const hydrateSession = (sess: any) => {
    const serverMs = new Date(sess.server_time || Date.now()).getTime();
    serverOffsetRef.current = serverMs - Date.now();
    expiresAtMsRef.current = new Date(sess.expires_at).getTime();
    const initialRem = Math.max(0, Math.floor((expiresAtMsRef.current - serverMs) / 1000));
    setSession(sess);
    setAnswers(sess.answers || {});
    setVisitedIds(sess.visited_ids || (sess.questions?.[0] ? [sess.questions[0].id] : []));
    setReviewIds(sess.marked_for_review_ids || []);
    setQTimes(sess.question_times || {});
    setCurrentIdx(Math.min(sess.current_question_index || 0, Math.max(0, (sess.questions?.length || 1) - 1)));
    setViolationCount(sess.violation_count || 0);
    setRemainingSec(initialRem);
    setStage("active");
  };

  const beginExam = async () => {
    if (!acknowledged) return;
    setError("");
    let camOk = false;
    if (cameraConsent || preview?.proctoring_config?.require_camera) {
      camOk = await requestCamera();
      if (preview?.proctoring_config?.require_camera && !camOk) {
        setError("This examination requires an active webcam. Please grant camera permission and try again.");
        return;
      }
    }
    if (preview?.integrity_config?.fullscreen) {
      await document.documentElement.requestFullscreen?.().catch(() => {});
    }
    try {
      const sess = await apiRequest(`${apiPrefix}/${examId}/start`, {
        method: "POST",
        body: JSON.stringify({ acknowledged_integrity: true, camera_consented: camOk }),
      });
      if (sess.status !== "in_progress") {
        const res = await apiRequest(`${apiPrefix}/attempts/${sess.attempt_id}/result`);
        setResult(res);
        setAiAnalysis(res.ai_analysis?.available ? res.ai_analysis : null);
        setStage("result");
        stopCamera();
      } else {
        hydrateSession(sess);
      }
    } catch (err: any) {
      setError(err.message || "Could not start examination.");
    }
  };

  const persistState = useCallback(
    async (patch: Record<string, any>) => {
      if (!session?.attempt_id) return;
      setSaveState("saving");
      try {
        const res = await apiRequest(`${apiPrefix}/attempts/${session.attempt_id}/state`, {
          method: "PATCH",
          body: JSON.stringify(patch),
        });
        if (res.status === "auto_submitted") {
          const finalRes = await apiRequest(`${apiPrefix}/attempts/${session.attempt_id}/result`);
          setResult(finalRes);
          setAiAnalysis(finalRes.ai_analysis?.available ? finalRes.ai_analysis : null);
          setStage("result");
          stopCamera();
          return;
        }
        if (res.server_time) {
          serverOffsetRef.current = new Date(res.server_time).getTime() - Date.now();
        }
        setSaveState("saved");
      } catch {
        setSaveState("offline");
      }
    },
    [apiPrefix, session?.attempt_id, stopCamera]
  );

  const performSubmit = useCallback(async () => {
    if (!session?.attempt_id || submittingRef.current) return;
    submittingRef.current = true;
    setShowSubmitModal(false);
    setStage("submitting");
    try {
      await persistState({ answers, visited_ids: visitedIds, marked_for_review_ids: reviewIds, question_times: qTimes, current_question_index: currentIdx });
      const res = await apiRequest(`${apiPrefix}/attempts/${session.attempt_id}/submit`, { method: "POST" });
      setResult(res);
      setAiAnalysis(res.ai_analysis?.available ? res.ai_analysis : null);
      setStage("result");
      if (document.fullscreenElement) await document.exitFullscreen?.().catch(() => {});
      stopCamera();
    } catch (err: any) {
      setError(err.message || "Submission failed. Please retry.");
      setStage("active");
    } finally {
      submittingRef.current = false;
    }
  }, [answers, apiPrefix, currentIdx, persistState, qTimes, reviewIds, session?.attempt_id, stopCamera, visitedIds]);

  const reportIntegrity = useCallback(
    async (event_type: string, details: string, severity = "warning") => {
      if (!session?.attempt_id || stage !== "active") return;
      try {
        const res = await apiRequest(`${apiPrefix}/attempts/${session.attempt_id}/integrity`, {
          method: "POST",
          body: JSON.stringify({ event_type, severity, details }),
        });
        setViolationCount(res.violation_count);
        if (res.policy_action === "warning") {
          setSecurityBanner(`Warning (${res.violation_count}/${res.max_violations}): ${event_type.replace(/_/g, " ")} detected and recorded.`);
        } else if (res.policy_action === "final_warning") {
          setSecurityBanner(`FINAL WARNING (${res.violation_count}/${res.max_violations}): Next violation triggers ${session?.integrity_config?.auto_submit_on_limit ? "automatic submission" : "review flag"}.`);
        } else if (res.policy_action === "auto_submitted") {
          const finalRes = await apiRequest(`${apiPrefix}/attempts/${session.attempt_id}/result`);
          setResult(finalRes);
          setAiAnalysis(finalRes.ai_analysis?.available ? finalRes.ai_analysis : null);
          setStage("result");
          stopCamera();
        } else if (res.policy_action === "flagged_for_review") {
          setSecurityBanner(`Violation threshold reached (${res.violation_count}/${res.max_violations}). This attempt is flagged for teacher review.`);
        }
      } catch {
        /* ignore network blip */
      }
    },
    [apiPrefix, session?.attempt_id, session?.integrity_config?.auto_submit_on_limit, stage, stopCamera]
  );

  // Authoritative countdown + per-question time tracking + 15m/5m/1m warnings
  useEffect(() => {
    if (stage !== "active" || !session) return;
    const interval = window.setInterval(() => {
      const serverNowMs = Date.now() + serverOffsetRef.current;
      const rem = Math.max(0, Math.floor((expiresAtMsRef.current - serverNowMs) / 1000));
      setRemainingSec(rem);

      const q = session.questions[currentIdx];
      if (q) {
        setQTimes((prev) => ({ ...prev, [q.id]: (prev[q.id] || 0) + 1 }));
      }

      if (rem <= 900 && rem > 300 && !warnedRef.current.m15) {
        warnedRef.current.m15 = true;
        setTimeWarning("15 minutes remaining. Review flagged questions soon.");
      } else if (rem <= 300 && rem > 60 && !warnedRef.current.m5) {
        warnedRef.current.m5 = true;
        setTimeWarning("5 minutes remaining! Please finalize your responses.");
      } else if (rem <= 60 && rem > 0 && !warnedRef.current.m1) {
        warnedRef.current.m1 = true;
        setTimeWarning("FINAL MINUTE remaining! Examination will auto-submit at 00:00:00.");
      }

      if (rem <= 0) {
        window.clearInterval(interval);
        performSubmit();
      }
    }, 1000);
    return () => window.clearInterval(interval);
  }, [stage, session, currentIdx, performSubmit]);

  // Browser security listeners (tab switch, blur, fullscreen exit, copy/paste restrictions)
  useEffect(() => {
    if (stage !== "active" || !session) return;
    const cfg = session.integrity_config || {};
    const pcfg = session.proctoring_config || {};

    const onVis = () => {
      if (document.hidden && cfg.tab_visibility) {
        reportIntegrity("tab_hidden", "Browser tab became hidden");
      }
    };
    const onBlur = () => {
      if (cfg.tab_visibility) {
        reportIntegrity("window_blur", "Examination window lost focus");
      }
    };
    const onFs = () => {
      if (!document.fullscreenElement && cfg.fullscreen) {
        reportIntegrity("fullscreen_exit", "Candidate exited fullscreen mode");
      }
    };
    const onCopy = (e: ClipboardEvent) => {
      if (!pcfg.block_copy_paste) return;
      const tag = (e.target as HTMLElement)?.tagName?.toLowerCase();
      if (tag === "textarea" || tag === "input") return;
      e.preventDefault();
      reportIntegrity("copy_attempt", "Attempted to copy question content");
    };
    const onPaste = (e: ClipboardEvent) => {
      if (!pcfg.block_copy_paste) return;
      const q = session.questions[currentIdx];
      if (q?.question_type === "coding") return; // Never hinder coding workflow
      e.preventDefault();
      reportIntegrity("paste_attempt", "Attempted to paste content during strict exam");
    };

    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("blur", onBlur);
    document.addEventListener("fullscreenchange", onFs);
    document.addEventListener("copy", onCopy);
    document.addEventListener("paste", onPaste);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("fullscreenchange", onFs);
      document.removeEventListener("copy", onCopy);
      document.removeEventListener("paste", onPaste);
    };
  }, [stage, session, currentIdx, reportIntegrity]);

  // Optional real FaceDetector API polling (only if browser natively supports it & consented)
  useEffect(() => {
    if (stage !== "active" || cameraStatus !== "active" || !faceDetectorSupported || !videoRef.current) return;
    const detector = new (window as any).FaceDetector({ fastMode: true, maxDetectedFaces: 3 });
    let absentTicks = 0;
    const id = window.setInterval(async () => {
      if (!videoRef.current || videoRef.current.readyState < 2) return;
      try {
        const faces = await detector.detect(videoRef.current);
        if (faces.length > 1) {
          reportIntegrity("multiple_faces", `Detected ${faces.length} faces in camera frame`);
        } else if (faces.length === 0) {
          absentTicks += 1;
          if (absentTicks >= 3) {
            reportIntegrity("no_face", "Candidate absent from frame across 3 checks");
            absentTicks = 0;
          }
        } else {
          absentTicks = 0;
        }
      } catch {
        /* ignore detector error */
      }
    }, 6000);
    return () => window.clearInterval(id);
  }, [stage, cameraStatus, faceDetectorSupported, reportIntegrity]);

  const currentQuestion = session?.questions?.[currentIdx];

  const goToIndex = useCallback(
    (nextIdx: number) => {
      if (!session?.questions?.length) return;
      const clamped = Math.max(0, Math.min(session.questions.length - 1, nextIdx));
      const nextQ = session.questions[clamped];
      const nextVisited = visitedIds.includes(nextQ.id) ? visitedIds : [...visitedIds, nextQ.id];
      setCurrentIdx(clamped);
      setVisitedIds(nextVisited);
      setPaletteOpen(false);
      persistState({ visited_ids: nextVisited, current_question_index: clamped, question_times: qTimes });
    },
    [persistState, qTimes, session?.questions, visitedIds]
  );

  const setQuestionAnswer = (qid: string, val: any) => {
    const next = { ...answers };
    if (val === undefined || val === null || val === "" || (Array.isArray(val) && val.length === 0)) {
      delete next[qid];
    } else {
      next[qid] = val;
    }
    setAnswers(next);
  };

  const handleSaveAndNext = async () => {
    if (!currentQuestion) return;
    const nextVisited = visitedIds.includes(currentQuestion.id) ? visitedIds : [...visitedIds, currentQuestion.id];
    const nextIdx = Math.min(session.questions.length - 1, currentIdx + 1);
    const nextQ = session.questions[nextIdx];
    const withNext = nextQ && !nextVisited.includes(nextQ.id) ? [...nextVisited, nextQ.id] : nextVisited;
    setVisitedIds(withNext);
    setCurrentIdx(nextIdx);
    await persistState({
      answers: { [currentQuestion.id]: answers[currentQuestion.id] ?? null },
      visited_ids: withNext,
      current_question_index: nextIdx,
      question_times: qTimes,
    });
  };

  const handleMarkForReview = async () => {
    if (!currentQuestion) return;
    const nextReview = reviewIds.includes(currentQuestion.id)
      ? reviewIds
      : [...reviewIds, currentQuestion.id];
    setReviewIds(nextReview);
    const nextIdx = Math.min(session.questions.length - 1, currentIdx + 1);
    const nextQ = session.questions[nextIdx];
    const nextVisited = nextQ && !visitedIds.includes(nextQ.id) ? [...visitedIds, nextQ.id] : visitedIds;
    setVisitedIds(nextVisited);
    setCurrentIdx(nextIdx);
    await persistState({
      answers: { [currentQuestion.id]: answers[currentQuestion.id] ?? null },
      marked_for_review_ids: nextReview,
      visited_ids: nextVisited,
      current_question_index: nextIdx,
    });
  };

  const handleClearResponse = async () => {
    if (!currentQuestion) return;
    const nextAns = { ...answers };
    delete nextAns[currentQuestion.id];
    setAnswers(nextAns);
    const nextReview = reviewIds.filter((id) => id !== currentQuestion.id);
    setReviewIds(nextReview);
    await persistState({
      answers: { [currentQuestion.id]: null },
      marked_for_review_ids: nextReview,
    });
  };

  const paletteCounts = useMemo(() => {
    const qs: any[] = session?.questions || [];
    let answered = 0;
    let notAnswered = 0;
    let markedOnly = 0;
    let answeredMarked = 0;
    let notVisited = 0;
    for (const q of qs) {
      const hasAns = isAnsweredValue(answers[q.id]);
      const isMarked = reviewIds.includes(q.id);
      const isVis = visitedIds.includes(q.id);
      if (hasAns && isMarked) answeredMarked += 1;
      else if (isMarked) markedOnly += 1;
      else if (hasAns) answered += 1;
      else if (isVis) notAnswered += 1;
      else notVisited += 1;
    }
    return { total: qs.length, answered, notAnswered, markedOnly, answeredMarked, notVisited };
  }, [answers, reviewIds, session?.questions, visitedIds]);

  const getPaletteStyle = (qid: string, idx: number) => {
    const hasAns = isAnsweredValue(answers[qid]);
    const isMarked = reviewIds.includes(qid);
    const isVis = visitedIds.includes(qid);
    const ring = idx === currentIdx ? "ring-2 ring-offset-1 ring-zeno-accent" : "";
    if (hasAns && isMarked) return `bg-violet-600 text-white relative ${ring}`;
    if (isMarked) return `bg-violet-500 text-white ${ring}`;
    if (hasAns) return `bg-emerald-600 text-white ${ring}`;
    if (isVis) return `bg-rose-500 text-white ${ring}`;
    return `bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-200 ${ring}`;
  };

  const triggerAiAnalysis = async () => {
    if (!result?.attempt_id) return;
    setAiBusy(true);
    try {
      const res = await apiRequest(`${apiPrefix}/attempts/${result.attempt_id}/ai-analysis`, { method: "POST" });
      setAiAnalysis(res);
    } catch (e: any) {
      setAiAnalysis({ available: false, notice: e.message });
    } finally {
      setAiBusy(false);
    }
  };

  /* =================== LOADING / ERROR =================== */
  if (stage === "loading" || stage === "submitting") {
    return (
      <div className="min-h-screen bg-zeno-bg flex items-center justify-center text-sm text-zeno-muted">
        {stage === "submitting" ? "Submitting examination & computing analytics…" : "Loading ZENO Examination Centre…"}
      </div>
    );
  }

  if (stage === "error") {
    return (
      <div className="min-h-screen bg-zeno-bg flex items-center justify-center p-6">
        <div className="zeno-card max-w-md w-full p-6 space-y-4 text-center">
          <AlertTriangle className="h-8 w-8 text-zeno-rose mx-auto" />
          <h1 className="text-lg font-bold">Unable to Open Examination</h1>
          <p className="text-xs text-zeno-muted">{error}</p>
          <button onClick={() => navigate("/assessments")} className="zeno-btn-primary w-full">Back to Assessment Centre</button>
        </div>
      </div>
    );
  }

  /* =================== INSTRUCTION SCREEN =================== */
  if (stage === "instructions" && preview) {
    const strict = preview.integrity_config?.fullscreen || preview.integrity_config?.tab_visibility;
    return (
      <div className="min-h-screen bg-zeno-bg text-zeno-ink flex flex-col">
        <header className="border-b border-zeno-border bg-zeno-surface px-6 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-xl bg-zeno-accent text-white flex items-center justify-center font-extrabold">Z</div>
            <div>
              <div className="text-sm font-extrabold">ZENO Examination Centre</div>
              <div className="text-[11px] text-zeno-muted">Computer-Based Testing (CBT) Portal</div>
            </div>
          </div>
          <button onClick={() => navigate("/assessments")} className="zeno-btn-secondary py-1.5 text-xs">Cancel</button>
        </header>

        <main className="flex-1 max-w-4xl w-full mx-auto p-6 space-y-6">
          <div className="zeno-card p-6 sm:p-8 space-y-6">
            <div>
              <span className="rounded-full bg-zeno-accent-soft px-3 py-1 text-[11px] font-bold uppercase text-zeno-accent">
                {isSelf ? "Personal Self-Assessment CBT" : "Institutional Examination"}
              </span>
              <h1 className="text-2xl sm:text-3xl font-extrabold mt-2">{preview.title}</h1>
              <p className="text-sm text-zeno-muted mt-1">{preview.subject} · Candidate: {user?.full_name} {(user as any)?.zeno_id ? `(${(user as any).zeno_id})` : ""}</p>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="rounded-xl bg-zeno-elevated p-3.5"><div className="text-zeno-muted uppercase font-semibold">Questions</div><div className="text-xl font-extrabold mt-1">{preview.question_count}</div></div>
              <div className="rounded-xl bg-zeno-elevated p-3.5"><div className="text-zeno-muted uppercase font-semibold">Duration</div><div className="text-xl font-extrabold mt-1">{preview.duration_minutes} min</div></div>
              <div className="rounded-xl bg-zeno-elevated p-3.5"><div className="text-zeno-muted uppercase font-semibold">Total Marks</div><div className="text-xl font-extrabold mt-1">{preview.total_marks}</div></div>
              <div className="rounded-xl bg-zeno-elevated p-3.5"><div className="text-zeno-muted uppercase font-semibold">Negative Mark</div><div className="text-xl font-extrabold mt-1">{preview.negative_marking || 0}</div></div>
            </div>

            {preview.source_note && (
              <div className="rounded-xl border border-zeno-teal/30 bg-zeno-teal/10 px-4 py-3 text-xs text-zeno-teal">
                <strong>Question Source ({preview.question_source?.replace(/_/g, " ")}):</strong> {preview.source_note}
              </div>
            )}

            <div className="space-y-3 text-xs leading-relaxed">
              <h2 className="text-sm font-bold">Instructions &amp; Navigation Legend</h2>
              <p className="text-zeno-muted">{preview.instructions}</p>
              <div className="grid sm:grid-cols-2 gap-2 pt-1">
                <div className="flex items-center gap-2"><span className="h-5 w-5 rounded bg-slate-200 dark:bg-slate-700 inline-block" /> Not Visited — Question not opened yet</div>
                <div className="flex items-center gap-2"><span className="h-5 w-5 rounded bg-rose-500 inline-block" /> Not Answered — Visited without answer</div>
                <div className="flex items-center gap-2"><span className="h-5 w-5 rounded bg-emerald-600 inline-block" /> Answered — Saved response</div>
                <div className="flex items-center gap-2"><span className="h-5 w-5 rounded bg-violet-500 inline-block" /> Marked for Review — Flagged to revisit</div>
              </div>
            </div>

            <div className="rounded-xl border border-zeno-amber/30 bg-zeno-amber/10 p-4 space-y-2 text-xs">
              <div className="font-bold text-zeno-amber flex items-center gap-1.5">
                <ShieldAlert className="h-4 w-4" /> Security &amp; Integrity Notice
              </div>
              <ul className="list-disc pl-5 space-y-1 text-zeno-muted">
                <li><strong>Server-Authoritative Timer:</strong> Countdown runs continuously on the backend and cannot be reset by refreshing, logging out, or modifying local storage.</li>
                {strict && <li><strong>Browser Monitoring:</strong> Fullscreen exits, tab switches, window focus losses, and copy/paste attempts are timestamped and logged (max violations: {preview.integrity_config?.max_violations ?? 3}).</li>}
                <li><strong>Honest Limitation:</strong> Browser monitoring records telemetry only; it cannot prevent external devices. No continuous audio is recorded.</li>
              </ul>
            </div>

            {(preview.proctoring_config?.camera_optional || preview.proctoring_config?.require_camera) && (
              <div className="rounded-xl border border-zeno-border p-4 space-y-3 text-xs">
                <div className="flex items-center justify-between">
                  <div className="font-bold flex items-center gap-2"><Camera className="h-4 w-4 text-zeno-accent" /> Optional Webcam Monitoring</div>
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input type="checkbox" checked={cameraConsent || Boolean(preview.proctoring_config?.require_camera)} disabled={Boolean(preview.proctoring_config?.require_camera)} onChange={(e) => setCameraConsent(e.target.checked)} />
                    Consent to camera preview
                  </label>
                </div>
                <p className="text-zeno-muted">Camera stays strictly local in your browser unless institutional evidence storage is configured. Native FaceDetector alerts run only when supported by your browser.</p>
                {cameraConsent && (
                  <button type="button" onClick={requestCamera} className="zeno-btn-secondary py-1.5 text-xs">Test Camera Preview</button>
                )}
                {cameraStatus === "active" && <video ref={videoRef} autoPlay muted playsInline className="w-40 rounded-lg border border-zeno-border" />}
              </div>
            )}

            {error && <div className="rounded-xl bg-zeno-rose/10 border border-zeno-rose/30 px-4 py-3 text-xs text-zeno-rose">{error}</div>}

            <label className="flex items-start gap-2.5 text-xs cursor-pointer">
              <input type="checkbox" className="mt-0.5" checked={acknowledged} onChange={(e) => setAcknowledged(e.target.checked)} />
              <span>I have read all instructions, understand the server-authoritative timer and monitoring notice, and am ready to begin.</span>
            </label>

            <button onClick={beginExam} disabled={!acknowledged} className="zeno-btn-primary w-full py-3 text-sm font-bold">
              START EXAMINATION
            </button>
          </div>
        </main>
      </div>
    );
  }

  /* =================== RESULT SCREEN =================== */
  if (stage === "result" && result) {
    const an = result.analytics || {};
    return (
      <div className="min-h-screen bg-zeno-bg text-zeno-ink p-4 sm:p-8">
        <div className="max-w-5xl mx-auto space-y-6">
          <div className="zeno-card p-6 sm:p-8 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <span className="rounded-full bg-zeno-teal/15 px-3 py-1 text-[11px] font-bold uppercase text-zeno-teal">
                {result.status?.replace(/_/g, " ")}
              </span>
              <h1 className="text-2xl font-extrabold mt-2">{result.exam_title}</h1>
              <p className="text-xs text-zeno-muted mt-1">{result.subject} · Source: {(result.question_source || "teacher").replace(/_/g, " ")}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              {result.results_published !== false && (
                <button onClick={triggerAiAnalysis} disabled={aiBusy} className="zeno-btn-primary py-2 text-xs">
                  <Sparkles className="h-4 w-4" /> {aiBusy ? "Analyzing…" : "AI Performance Analysis"}
                </button>
              )}
              <button onClick={() => navigate("/assessments")} className="zeno-btn-secondary py-2 text-xs">
                Back to Centre
              </button>
            </div>
          </div>

          {result.results_published === false ? (
            <div className="zeno-card p-6 text-sm text-zeno-muted">{result.message}</div>
          ) : (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                {[
                  ["Score", `${result.score} / ${an.max_possible_marks || result.score}`],
                  ["Percentage", `${result.percentage}%`],
                  ["Accuracy", `${an.accuracy_percent ?? 0}%`],
                  ["Correct / Wrong", `${result.correct_count} / ${result.incorrect_count}`],
                  ["Unanswered / Time", `${result.unanswered_count} / ${formatHMS(an.time_spent_seconds || 0)}`],
                ].map(([k, v]) => (
                  <div key={String(k)} className="zeno-card p-4">
                    <div className="text-[10px] font-semibold uppercase text-zeno-muted">{k}</div>
                    <div className="text-lg font-extrabold mt-1">{v}</div>
                  </div>
                ))}
              </div>

              {aiAnalysis && (
                <div className={`zeno-card p-6 space-y-2 text-xs whitespace-pre-wrap ${aiAnalysis.available ? "border-zeno-accent/40" : "border-zeno-amber/40"}`}>
                  <div className="font-bold text-sm flex items-center gap-2">
                    <Sparkles className="h-4 w-4 text-zeno-accent" />
                    {aiAnalysis.available ? `AI Diagnostic Coach (${aiAnalysis.provider}/${aiAnalysis.model})` : "AI Analysis Unavailable"}
                  </div>
                  <div className="text-zeno-muted leading-relaxed">{aiAnalysis.available ? aiAnalysis.summary : aiAnalysis.notice}</div>
                </div>
              )}

              <div className="grid md:grid-cols-2 gap-4">
                <div className="zeno-card p-5 space-y-2.5 text-xs">
                  <h2 className="font-bold text-sm">Topic-Wise Performance</h2>
                  {Object.entries(an.topic_wise || {}).map(([topic, st]: any) => (
                    <div key={topic} className="space-y-1">
                      <div className="flex justify-between font-medium">
                        <span>{topic}</span>
                        <span className={st.accuracy_percent < 60 ? "text-zeno-rose font-bold" : "text-zeno-teal font-bold"}>
                          {st.correct}/{st.total} ({st.accuracy_percent}%)
                        </span>
                      </div>
                      <div className="h-1.5 rounded-full bg-zeno-elevated overflow-hidden">
                        <div className={`h-full ${st.accuracy_percent < 60 ? "bg-zeno-rose" : "bg-zeno-teal"}`} style={{ width: `${st.accuracy_percent}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
                <div className="zeno-card p-5 space-y-2.5 text-xs">
                  <h2 className="font-bold text-sm">Difficulty &amp; Security Summary</h2>
                  {Object.entries(an.difficulty_wise || {}).map(([diff, st]: any) => (
                    <div key={diff} className="flex justify-between border-b border-zeno-border pb-1.5 capitalize">
                      <span>{diff}</span>
                      <span>{st.correct}/{st.total} correct</span>
                    </div>
                  ))}
                  <div className="pt-2 text-zeno-muted">
                    <strong>Strong topics:</strong> {(an.strong_topics || []).join(", ") || "—"}<br />
                    <strong>Weak topics:</strong> {(an.weak_topics || []).join(", ") || "—"}<br />
                    <strong>Security events logged:</strong> {result.violation_count || 0}
                  </div>
                </div>
              </div>

              {(an.breakdown || []).length > 0 && (
                <div className="zeno-card p-5 space-y-3">
                  <h2 className="font-bold text-sm">Question Review &amp; Explanations</h2>
                  <div className="space-y-3 max-h-[520px] overflow-y-auto pr-1">
                    {an.breakdown.map((b: any, i: number) => (
                      <div key={b.question_id} className="rounded-xl border border-zeno-border p-4 text-xs space-y-1.5">
                        <div className="flex justify-between gap-2">
                          <span className="font-bold">Q{i + 1}. {b.prompt}</span>
                          <span className={`shrink-0 font-bold uppercase ${b.correct === true ? "text-zeno-teal" : b.needs_manual_review ? "text-zeno-amber" : "text-zeno-rose"}`}>
                            {b.needs_manual_review ? "Pending Review" : b.correct ? `+${b.awarded}` : `${b.awarded}`} · {b.time_spent_seconds}s
                          </span>
                        </div>
                        <div className="text-zeno-muted">Topic: {b.topic} · Type: {b.question_type}</div>
                        {b.explanation && <div className="rounded bg-zeno-elevated p-2 text-zeno-ink">{b.explanation}</div>}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    );
  }

  /* =================== ACTIVE CBT EXAMINATION PLAYER =================== */
  const q = currentQuestion;
  const isMarked = q ? reviewIds.includes(q.id) : false;

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-[#0b0f17] text-slate-900 dark:text-slate-100 flex flex-col select-none">
      {/* TOP HEADER (ION DIGITAL ZONE STYLE) */}
      <header className="sticky top-0 z-30 border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-[#121826] px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="h-9 w-9 rounded-lg bg-zeno-accent text-white flex items-center justify-center font-extrabold shrink-0">Z</div>
          <div className="min-w-0">
            <div className="text-sm font-extrabold truncate">{session.title}</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
              {session.subject} · {session.candidate_name} {session.candidate_zeno_id ? `(${session.candidate_zeno_id})` : ""} · {new Date().toLocaleDateString()}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 sm:gap-3 text-xs">
          <span className="hidden md:inline-block rounded-lg bg-slate-100 dark:bg-slate-800 px-2.5 py-1 font-semibold">
            {paletteCounts.total} Qs · {session.total_marks} Marks
          </span>
          <span className={`rounded-lg px-2 py-1 font-semibold ${saveState === "saved" ? "bg-emerald-500/10 text-emerald-600" : saveState === "saving" ? "bg-amber-500/10 text-amber-600" : "bg-rose-500/10 text-rose-600"}`}>
            {saveState === "saved" ? "Saved" : saveState === "saving" ? "Saving…" : "Offline"}
          </span>
          <div className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 font-mono text-base font-extrabold ${remainingSec <= 300 ? "bg-rose-600 text-white animate-pulse" : remainingSec <= 900 ? "bg-amber-500/20 text-amber-700 dark:text-amber-300" : "bg-zeno-accent-soft text-zeno-accent"}`}>
            <Clock className="h-4 w-4" />
            {formatHMS(remainingSec)}
          </div>
          {session.integrity_config?.fullscreen && !document.fullscreenElement && (
            <button onClick={() => document.documentElement.requestFullscreen?.().catch(() => {})} className="rounded-lg border border-slate-300 dark:border-slate-700 p-1.5" title="Re-enter fullscreen">
              <Maximize className="h-4 w-4" />
            </button>
          )}
          <button onClick={() => setPaletteOpen(!paletteOpen)} className="lg:hidden rounded-lg border border-slate-300 dark:border-slate-700 p-1.5" aria-label="Toggle palette">
            <LayoutGrid className="h-4 w-4" />
          </button>
        </div>
      </header>

      {/* Warning Banners */}
      {timeWarning && (
        <div className="bg-amber-500/15 border-b border-amber-500/30 px-4 py-2 text-xs font-bold text-amber-800 dark:text-amber-300 flex items-center justify-between">
          <span className="flex items-center gap-2"><Clock className="h-4 w-4" /> {timeWarning}</span>
          <button onClick={() => setTimeWarning("")}><X className="h-3.5 w-3.5" /></button>
        </div>
      )}
      {securityBanner && (
        <div className="bg-rose-500/15 border-b border-rose-500/30 px-4 py-2 text-xs font-bold text-rose-700 dark:text-rose-300 flex items-center justify-between">
          <span className="flex items-center gap-2"><ShieldAlert className="h-4 w-4" /> {securityBanner}</span>
          <button onClick={() => setSecurityBanner("")}><X className="h-3.5 w-3.5" /></button>
        </div>
      )}

      {/* MAIN CBT WORKSPACE */}
      <div className="flex-1 flex min-h-0">
        {/* Main Question Area */}
        <main className="flex-1 flex flex-col justify-between p-4 sm:p-6 overflow-y-auto">
          {q && (
            <div className="max-w-4xl w-full mx-auto space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 pb-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-base font-extrabold">Question {currentIdx + 1} of {session.questions.length}</span>
                  <span className="rounded bg-slate-200 dark:bg-slate-800 px-2 py-0.5 text-[10px] font-bold uppercase">{q.question_type.replace(/_/g, " ")}</span>
                  <span className="rounded bg-zeno-accent-soft px-2 py-0.5 text-[10px] font-bold uppercase text-zeno-accent">{q.topic}</span>
                </div>
                <div className="text-xs font-semibold">
                  <span className="text-emerald-600">+{q.marks}</span>
                  {session.negative_marking > 0 && <span className="ml-2 text-rose-600">-{session.negative_marking}</span>}
                  <span className="ml-2 text-slate-400 capitalize">{q.difficulty}</span>
                </div>
              </div>

              <div className="text-base sm:text-lg font-medium leading-relaxed whitespace-pre-wrap">
                {q.prompt}
              </div>

              {q.image_url && (
                <img src={q.image_url} alt="Question diagram" className="max-h-72 rounded-xl border border-slate-200 dark:border-slate-700" />
              )}

              {/* Answer Input Control */}
              <div className="space-y-2.5 pt-2 select-text">
                {(q.question_type === "mcq" || q.question_type === "true_false") && (
                  <div className="space-y-2.5">
                    {(q.options || []).map((opt: string, oi: number) => {
                      const selected = String(answers[q.id]) === String(oi);
                      return (
                        <label
                          key={oi}
                          className={`flex items-start gap-3 rounded-xl border p-4 cursor-pointer text-sm transition ${
                            selected ? "border-zeno-accent bg-zeno-accent-soft font-semibold" : "border-slate-200 dark:border-slate-700 bg-white dark:bg-[#121826] hover:border-zeno-accent/50"
                          }`}
                        >
                          <input
                            type="radio"
                            name={`q-${q.id}`}
                            checked={selected}
                            onChange={() => setQuestionAnswer(q.id, oi)}
                            className="mt-1"
                          />
                          <span>{String.fromCharCode(65 + oi)}. {opt}</span>
                        </label>
                      );
                    })}
                  </div>
                )}

                {q.question_type === "multi_select" && (
                  <div className="space-y-2.5">
                    <p className="text-xs text-slate-500">Select all correct options.</p>
                    {(q.options || []).map((opt: string, oi: number) => {
                      const cur: number[] = Array.isArray(answers[q.id]) ? answers[q.id] : [];
                      const checked = cur.includes(oi);
                      return (
                        <label
                          key={oi}
                          className={`flex items-start gap-3 rounded-xl border p-4 cursor-pointer text-sm transition ${
                            checked ? "border-zeno-accent bg-zeno-accent-soft font-semibold" : "border-slate-200 dark:border-slate-700 bg-white dark:bg-[#121826]"
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => {
                              const next = checked ? cur.filter((x) => x !== oi) : [...cur, oi].sort((a, b) => a - b);
                              setQuestionAnswer(q.id, next);
                            }}
                            className="mt-1"
                          />
                          <span>{String.fromCharCode(65 + oi)}. {opt}</span>
                        </label>
                      );
                    })}
                  </div>
                )}

                {q.question_type === "numerical" && (
                  <input
                    type="number"
                    step="any"
                    className="zeno-input max-w-xs text-base font-mono"
                    placeholder="Enter numerical value…"
                    value={answers[q.id] ?? ""}
                    onChange={(e) => setQuestionAnswer(q.id, e.target.value)}
                  />
                )}

                {q.question_type === "coding" && (
                  <textarea
                    className="w-full min-h-[220px] rounded-xl border border-slate-700 bg-slate-950 text-emerald-200 font-mono text-xs p-4 focus:outline-none focus:ring-2 focus:ring-zeno-accent"
                    placeholder="// Write your solution code here…"
                    value={answers[q.id] ?? ""}
                    onChange={(e) => setQuestionAnswer(q.id, e.target.value)}
                  />
                )}

                {["short_answer", "long_answer", "case_study"].includes(q.question_type) && (
                  <textarea
                    className="zeno-input min-h-[160px] text-sm"
                    placeholder="Write your clear, structured response here…"
                    value={answers[q.id] ?? ""}
                    onChange={(e) => setQuestionAnswer(q.id, e.target.value)}
                  />
                )}
              </div>
            </div>
          )}

          {/* Bottom Navigation Bar */}
          <div className="max-w-4xl w-full mx-auto mt-8 border-t border-slate-200 dark:border-slate-800 pt-4 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-2">
              <button onClick={() => goToIndex(currentIdx - 1)} disabled={currentIdx === 0} className="zeno-btn-secondary py-2 px-3 text-xs">
                <ArrowLeft className="h-3.5 w-3.5" /> Previous
              </button>
              <button onClick={handleMarkForReview} className="rounded-xl bg-violet-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-violet-700 inline-flex items-center gap-1.5">
                <Flag className="h-3.5 w-3.5" /> {isMarked ? "Flagged & Next" : "Mark for Review & Next"}
              </button>
              <button onClick={handleClearResponse} className="zeno-btn-secondary py-2 px-3 text-xs">
                <Trash2 className="h-3.5 w-3.5" /> Clear
              </button>
            </div>
            <div className="flex flex-wrap gap-2">
              <button onClick={handleSaveAndNext} className="zeno-btn-primary py-2 px-4 text-xs">
                Save &amp; Next <ArrowRight className="h-3.5 w-3.5" />
              </button>
              <button onClick={() => setShowSubmitModal(true)} className="rounded-xl bg-emerald-600 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-700 inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5" /> Submit Exam
              </button>
            </div>
          </div>
        </main>

        {/* Right Question Palette Sidebar */}
        <aside className={`${paletteOpen ? "fixed inset-y-0 right-0 z-40 flex" : "hidden"} lg:flex w-80 shrink-0 flex-col border-l border-slate-200 dark:border-slate-800 bg-white dark:bg-[#121826] p-4 gap-4 overflow-y-auto`}>
          <div className="flex items-center justify-between">
            <h2 className="font-bold text-sm">Question Palette</h2>
            <button className="lg:hidden" onClick={() => setPaletteOpen(false)}><X className="h-4 w-4" /></button>
          </div>

          {cameraStatus !== "off" && (
            <div className="rounded-xl border border-slate-200 dark:border-slate-700 p-2 space-y-1">
              <div className="flex items-center justify-between text-[10px] font-semibold">
                <span className="flex items-center gap-1">
                  {cameraStatus === "active" ? <Camera className="h-3 w-3 text-emerald-500" /> : <CameraOff className="h-3 w-3 text-rose-500" />}
                  Webcam: {cameraStatus}
                </span>
                <span className="text-slate-400">{faceDetectorSupported ? "Face API ON" : "Preview only"}</span>
              </div>
              {cameraStatus === "active" && <video ref={videoRef} autoPlay muted playsInline className="w-full h-28 object-cover rounded-lg bg-black" />}
            </div>
          )}

          {/* Legend with Live Counts */}
          <div className="grid grid-cols-2 gap-2 text-[10px] font-semibold">
            <div className="flex items-center gap-1.5"><span className="h-5 w-5 rounded bg-emerald-600 text-white flex items-center justify-center">{paletteCounts.answered}</span> Answered</div>
            <div className="flex items-center gap-1.5"><span className="h-5 w-5 rounded bg-rose-500 text-white flex items-center justify-center">{paletteCounts.notAnswered}</span> Not Answered</div>
            <div className="flex items-center gap-1.5"><span className="h-5 w-5 rounded bg-slate-200 dark:bg-slate-700 flex items-center justify-center">{paletteCounts.notVisited}</span> Not Visited</div>
            <div className="flex items-center gap-1.5"><span className="h-5 w-5 rounded bg-violet-500 text-white flex items-center justify-center">{paletteCounts.markedOnly}</span> Marked Review</div>
            <div className="col-span-2 flex items-center gap-1.5"><span className="h-5 w-5 rounded bg-violet-600 text-white flex items-center justify-center">{paletteCounts.answeredMarked}</span> Answered &amp; Marked for Review</div>
          </div>

          <div className="grid grid-cols-5 gap-2">
            {session.questions.map((qq: any, idx: number) => (
              <button
                key={qq.id}
                onClick={() => goToIndex(idx)}
                className={`h-9 rounded-lg text-xs font-bold transition ${getPaletteStyle(qq.id, idx)}`}
              >
                {idx + 1}
              </button>
            ))}
          </div>

          <div className="mt-auto pt-3 border-t border-slate-200 dark:border-slate-800 space-y-2 text-[11px] text-slate-500">
            <div>Violations logged: <strong className={violationCount > 0 ? "text-rose-500" : ""}>{violationCount}</strong> / {session.integrity_config?.max_violations ?? 3}</div>
            <div>Refreshes restored: <strong>{session.refresh_count || 0}</strong></div>
            <button onClick={() => setShowSubmitModal(true)} className="w-full rounded-xl bg-emerald-600 py-2.5 text-xs font-bold text-white hover:bg-emerald-700">
              Submit Examination
            </button>
          </div>
        </aside>
      </div>

      {/* Submit Confirmation Modal */}
      {showSubmitModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm">
          <div className="zeno-card w-full max-w-md p-6 space-y-4">
            <h3 className="text-lg font-extrabold">Confirm Examination Submission</h3>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div className="rounded-lg bg-zeno-elevated p-3">Total Questions: <strong>{paletteCounts.total}</strong></div>
              <div className="rounded-lg bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 p-3">Answered: <strong>{paletteCounts.answered + paletteCounts.answeredMarked}</strong></div>
              <div className="rounded-lg bg-rose-500/10 text-rose-700 dark:text-rose-300 p-3">Unanswered: <strong>{paletteCounts.notAnswered + paletteCounts.notVisited}</strong></div>
              <div className="rounded-lg bg-violet-500/10 text-violet-700 dark:text-violet-300 p-3">Marked Review: <strong>{paletteCounts.markedOnly + paletteCounts.answeredMarked}</strong></div>
            </div>
            <div className="text-xs text-zeno-muted">Time remaining: <strong className="font-mono">{formatHMS(remainingSec)}</strong>. Once submitted, you cannot modify your answers.</div>
            <div className="flex justify-end gap-2 pt-2">
              <button onClick={() => setShowSubmitModal(false)} className="zeno-btn-secondary">Return to Exam</button>
              <button onClick={performSubmit} className="rounded-xl bg-emerald-600 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-700">Confirm &amp; Submit</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
