import React, { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Brain,
  CheckCircle2,
  Copy,
  Edit3,
  Paperclip,
  Plus,
  RefreshCw,
  Search,
  Send,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  X,
} from "lucide-react";
import { apiRequest, streamMentorMessage } from "../../api/client";

function renderFormattedText(text: string) {
  const parts = text.split(/(```[\s\S]*?```)/g);
  return parts.map((part, i) => {
    if (part.startsWith("```") && part.endsWith("```")) {
      const inner = part.slice(3, -3).replace(/^[a-zA-Z0-9_+-]+\n/, "");
      return (
        <pre
          key={i}
          className="my-2 overflow-x-auto rounded-xl bg-slate-900 text-slate-100 p-3 text-xs font-mono leading-relaxed"
        >
          <code>{inner}</code>
        </pre>
      );
    }
    return (
      <span key={i} className="whitespace-pre-wrap">
        {part}
      </span>
    );
  });
}

export function MentorPage() {
  const [status, setStatus] = useState<any>(null);
  const [health, setHealth] = useState<any>(null);
  const [checkingHealth, setCheckingHealth] = useState(false);

  const [convs, setConvs] = useState<any[]>([]);
  const [convSearch, setConvSearch] = useState("");
  const [activeId, setActiveId] = useState<string | null>(null);
  const [activeTitle, setActiveTitle] = useState("");
  const [attachments, setAttachments] = useState<any[]>([]);
  const [messages, setMessages] = useState<any[]>([]);

  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const [infoMsg, setInfoMsg] = useState("");

  const [showMemories, setShowMemories] = useState(false);
  const [memories, setMemories] = useState<any[]>([]);
  const [memInput, setMemInput] = useState("");
  const [memCategory, setMemCategory] = useState("struggle");

  const loadConvs = async (q = convSearch) => {
    const cv = await apiRequest(`/mentor/conversations${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ""}`);
    setConvs(cv);
    return cv;
  };

  const loadAll = async () => {
    const [st, cv, mem] = await Promise.all([
      apiRequest("/mentor/status"),
      loadConvs(""),
      apiRequest("/mentor/memories"),
    ]);
    setStatus(st);
    setMemories(mem);
    if (cv.length && !activeId) {
      await selectConv(cv[0].id);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const selectConv = async (id: string) => {
    setActiveId(id);
    setError("");
    const detail = await apiRequest(`/mentor/conversations/${id}`);
    setActiveTitle(detail.title);
    setAttachments(detail.attachments || []);
    setMessages(detail.messages || []);
  };

  const newConv = async () => {
    const c = await apiRequest("/mentor/conversations", { method: "POST", body: JSON.stringify({ title: "New conversation" }) });
    setConvs([c, ...convs]);
    setActiveId(c.id);
    setActiveTitle(c.title);
    setAttachments([]);
    setMessages([]);
    setError("");
  };

  const renameConv = async () => {
    if (!activeId) return;
    const next = window.prompt("Rename conversation:", activeTitle);
    if (!next || !next.trim()) return;
    await apiRequest(`/mentor/conversations/${activeId}`, { method: "PATCH", body: JSON.stringify({ title: next.trim() }) });
    setActiveTitle(next.trim());
    await loadConvs();
  };

  const deleteConv = async (id: string) => {
    if (!window.confirm("Delete this conversation permanently?")) return;
    await apiRequest(`/mentor/conversations/${id}`, { method: "DELETE" });
    const rest = await loadConvs();
    if (activeId === id) {
      if (rest.length) await selectConv(rest[0].id);
      else {
        setActiveId(null);
        setMessages([]);
        setAttachments([]);
      }
    }
  };

  const uploadAttachment = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError("");
    let cid = activeId;
    if (!cid) {
      const c = await apiRequest("/mentor/conversations", { method: "POST", body: JSON.stringify({ title: file.name }) });
      cid = c.id;
      setActiveId(c.id);
      setActiveTitle(c.title);
      await loadConvs();
    }
    const fd = new FormData();
    fd.append("file", file);
    try {
      const doc = await apiRequest(`/mentor/conversations/${cid}/attachments`, { method: "POST", body: fd });
      setAttachments((prev) => [...prev, doc]);
      setInfoMsg(`Attached ${doc.filename} (${doc.extraction_status}).`);
    } catch (err: any) {
      setError(err.message);
    }
    e.target.value = "";
  };

  const removeAttachment = async (docId: string) => {
    if (!activeId) return;
    await apiRequest(`/mentor/conversations/${activeId}/attachments/${docId}`, { method: "DELETE" });
    setAttachments((prev) => prev.filter((a) => a.id !== docId));
  };

  const runHealthCheck = async () => {
    setCheckingHealth(true);
    setError("");
    try {
      setHealth(await apiRequest("/mentor/health"));
    } catch (err: any) {
      setError(err.message);
    } finally {
      setCheckingHealth(false);
    }
  };

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || streaming) return;
    setError("");
    setInfoMsg("");
    let cid = activeId;
    if (!cid) {
      const c = await apiRequest("/mentor/conversations", { method: "POST", body: JSON.stringify({ title: input.slice(0, 60) }) });
      cid = c.id;
      setActiveId(c.id);
      setActiveTitle(c.title);
      setConvs([c, ...convs]);
    }
    const text = input.trim();
    setInput("");
    const tempAssistantId = `temp-${Date.now()}`;
    setMessages((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", content: text }, { id: tempAssistantId, role: "assistant", content: "" }]);
    setStreaming(true);

    try {
      await streamMentorMessage(cid!, text, (ev) => {
        if (ev.type === "token" && ev.text) {
          setMessages((prev) => prev.map((m) => (m.id === tempAssistantId ? { ...m, content: m.content + ev.text } : m)));
        } else if (ev.type === "done") {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === tempAssistantId ? { ...m, id: ev.message_id || tempAssistantId, provider: ev.provider, model: ev.model, sources: ev.sources } : m
            )
          );
          loadConvs().catch(() => {});
        } else if (ev.type === "error") {
          setError(ev.detail || "Streaming error.");
        }
      });
    } catch (err: any) {
      setMessages((prev) => prev.filter((m) => m.id !== tempAssistantId));
      setError(err.message || "AI Mentor is currently unavailable.");
    } finally {
      setStreaming(false);
    }
  };

  const regenerate = async () => {
    if (!activeId || streaming) return;
    setError("");
    setStreaming(true);
    const tempAssistantId = `regen-${Date.now()}`;
    setMessages((prev) => {
      const trimmed = prev.length && prev[prev.length - 1].role === "assistant" ? prev.slice(0, -1) : prev;
      return [...trimmed, { id: tempAssistantId, role: "assistant", content: "" }];
    });
    try {
      const token = localStorage.getItem("zeno_access_token");
      const res = await fetch(`/api/v1/mentor/conversations/${activeId}/regenerate`, {
        method: "POST",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
        throw new Error(err.detail || "Unable to regenerate.");
      }
      const reader = res.body?.getReader();
      if (!reader) throw new Error("Missing stream reader.");
      const decoder = new TextDecoder();
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const parts = buf.split("\n\n");
        buf = parts.pop() || "";
        for (const p of parts) {
          if (!p.trim().startsWith("data:")) continue;
          const ev = JSON.parse(p.trim().slice(5).trim());
          if (ev.type === "token" && ev.text) {
            setMessages((prev) => prev.map((m) => (m.id === tempAssistantId ? { ...m, content: m.content + ev.text } : m)));
          } else if (ev.type === "done") {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId ? { ...m, id: ev.message_id || tempAssistantId, provider: ev.provider, model: ev.model, sources: ev.sources } : m
              )
            );
          } else if (ev.type === "error") {
            setError(ev.detail || "Regeneration failed.");
          }
        }
      }
    } catch (err: any) {
      setMessages((prev) => prev.filter((m) => m.id !== tempAssistantId));
      setError(err.message);
    } finally {
      setStreaming(false);
    }
  };

  const addMemory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!memInput.trim()) return;
    await apiRequest("/mentor/memories", { method: "POST", body: JSON.stringify({ category: memCategory, content: memInput.trim() }) });
    setMemInput("");
    setMemories(await apiRequest("/mentor/memories"));
  };

  const editMemory = async (m: any) => {
    const next = window.prompt("Update saved memory:", m.content);
    if (!next || !next.trim()) return;
    await apiRequest(`/mentor/memories/${m.id}`, { method: "PATCH", body: JSON.stringify({ content: next.trim() }) });
    setMemories(await apiRequest("/mentor/memories"));
  };

  const toggleMemory = async (m: any) => {
    await apiRequest(`/mentor/memories/${m.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !m.is_active }) });
    setMemories(await apiRequest("/mentor/memories"));
  };

  const deleteMemory = async (id: string) => {
    await apiRequest(`/mentor/memories/${id}`, { method: "DELETE" });
    setMemories(await apiRequest("/mentor/memories"));
  };

  const sendFeedback = async (msgId: string, fb: number) => {
    await apiRequest(`/mentor/messages/${msgId}/feedback`, { method: "POST", body: JSON.stringify({ feedback: fb }) });
    setMessages((prev) => prev.map((m) => (m.id === msgId ? { ...m, feedback: fb } : m)));
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">Provider-Independent LLM Gateway</p>
          <h1 className="text-2xl font-extrabold tracking-tight">ZENO Personal AI Mentor</h1>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={runHealthCheck} disabled={checkingHealth} className="zeno-btn-secondary py-2 text-xs">
            <Activity className={`h-3.5 w-3.5 ${checkingHealth ? "animate-pulse" : ""}`} /> Check AI Health
          </button>
          <button onClick={() => setShowMemories(!showMemories)} className="zeno-btn-secondary py-2 text-xs">
            <Brain className="h-3.5 w-3.5" /> Memories ({memories.filter((m) => m.is_active).length})
          </button>
          <button onClick={newConv} className="zeno-btn-primary py-2 text-xs">
            <Plus className="h-3.5 w-3.5" /> New chat
          </button>
        </div>
      </div>

      {health && (
        <div className={`rounded-xl border px-4 py-3 text-xs flex items-center gap-2 ${health.healthy ? "border-zeno-teal/30 bg-zeno-teal/10 text-zeno-teal" : "border-zeno-rose/30 bg-zeno-rose/10 text-zeno-rose"}`}>
          {health.healthy ? <CheckCircle2 className="h-4 w-4 shrink-0" /> : <AlertTriangle className="h-4 w-4 shrink-0" />}
          {health.healthy
            ? `Connected live to ${health.active_provider} (${health.active_model}) · ${health.latency_ms} ms`
            : `Health check failed (${health.error_code}): ${health.message}`}
        </div>
      )}

      {status && !status.available && (
        <div className="rounded-xl border border-zeno-amber/40 bg-zeno-amber/10 p-4 flex items-start gap-3 text-xs">
          <AlertTriangle className="h-4 w-4 text-zeno-amber shrink-0 mt-0.5" />
          <div>
            <div className="font-bold text-zeno-amber">Live LLM Provider Not Configured</div>
            <p className="text-zeno-muted mt-0.5">{status.notice}</p>
          </div>
        </div>
      )}

      {infoMsg && <div className="rounded-xl border border-zeno-accent/30 bg-zeno-accent-soft px-4 py-2 text-xs text-zeno-accent">{infoMsg}</div>}

      {showMemories && (
        <div className="zeno-card p-5 space-y-3">
          <h2 className="text-sm font-bold">Persistent Memories (Review, Edit &amp; Privacy Controls)</h2>
          <p className="text-xs text-zeno-muted">Only active memories enter mentor context. Review, correct, pause, or delete any item anytime.</p>
          <form onSubmit={addMemory} className="flex flex-col sm:flex-row gap-2">
            <select className="zeno-input sm:w-40" value={memCategory} onChange={(e) => setMemCategory(e.target.value)}>
              <option value="struggle">Struggle</option>
              <option value="preference">Preference</option>
              <option value="goal">Goal</option>
              <option value="achievement">Achievement</option>
              <option value="context">Context</option>
            </select>
            <input className="zeno-input flex-1" required minLength={3} placeholder='e.g. "Prefer visual analogies when learning algorithms"' value={memInput} onChange={(e) => setMemInput(e.target.value)} />
            <button type="submit" className="zeno-btn-primary shrink-0">Save memory</button>
          </form>
          <div className="space-y-2">
            {memories.length === 0 && <div className="text-xs text-zeno-muted">No saved memories yet.</div>}
            {memories.map((m) => (
              <div key={m.id} className="flex items-center justify-between gap-3 rounded-xl border border-zeno-border px-3.5 py-2.5 text-xs">
                <div>
                  <span className="rounded bg-zeno-elevated px-1.5 py-0.5 text-[10px] font-semibold uppercase mr-2">{m.category}</span>
                  <span className={m.is_active ? "" : "line-through text-zeno-muted"}>{m.content}</span>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button onClick={() => editMemory(m)} className="text-zeno-muted hover:text-zeno-ink" aria-label="Edit memory"><Edit3 className="h-3.5 w-3.5" /></button>
                  <button onClick={() => toggleMemory(m)} className="text-zeno-accent font-semibold">{m.is_active ? "Pause" : "Enable"}</button>
                  <button onClick={() => deleteMemory(m.id)} className="text-zeno-rose" aria-label="Delete memory"><Trash2 className="h-3.5 w-3.5" /></button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid lg:grid-cols-4 gap-4 min-h-[560px]">
        {/* Thread sidebar */}
        <div className="zeno-card p-3 space-y-2 max-h-[600px] overflow-y-auto">
          <div className="relative">
            <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-zeno-muted" />
            <input
              className="zeno-input py-1.5 pl-8 text-xs"
              placeholder="Search chats…"
              value={convSearch}
              onChange={(e) => {
                setConvSearch(e.target.value);
                loadConvs(e.target.value).catch(() => {});
              }}
            />
          </div>
          {convs.length === 0 && <p className="px-2 py-4 text-xs text-zeno-muted">No conversations yet.</p>}
          {convs.map((c) => (
            <div
              key={c.id}
              className={`group flex items-center justify-between gap-1 rounded-xl px-3 py-2 text-xs transition ${
                activeId === c.id ? "bg-zeno-accent-soft text-zeno-accent font-semibold" : "text-zeno-muted hover:bg-zeno-elevated"
              }`}
            >
              <button onClick={() => selectConv(c.id)} className="flex-1 text-left truncate">
                {c.title}
              </button>
              <button onClick={() => deleteConv(c.id)} className="opacity-0 group-hover:opacity-100 text-zeno-muted hover:text-zeno-rose" aria-label="Delete chat">
                <Trash2 className="h-3 w-3" />
              </button>
            </div>
          ))}
        </div>

        {/* Chat area */}
        <div className="lg:col-span-3 zeno-card flex flex-col max-h-[600px]">
          {activeId && (
            <div className="flex items-center justify-between border-b border-zeno-border px-4 py-2.5 text-xs">
              <div className="font-bold truncate">{activeTitle}</div>
              <button onClick={renameConv} className="inline-flex items-center gap-1 text-zeno-muted hover:text-zeno-ink">
                <Edit3 className="h-3 w-3" /> Rename
              </button>
            </div>
          )}

          {attachments.length > 0 && (
            <div className="flex flex-wrap gap-2 border-b border-zeno-border bg-zeno-elevated/40 px-4 py-2">
              {attachments.map((doc) => (
                <span key={doc.id} className="inline-flex items-center gap-1.5 rounded-full bg-zeno-surface border border-zeno-border px-2.5 py-1 text-[11px]">
                  <Paperclip className="h-3 w-3 text-zeno-accent" />
                  {doc.filename}
                  <button onClick={() => removeAttachment(doc.id)} aria-label="Remove attachment"><X className="h-3 w-3 text-zeno-muted hover:text-zeno-rose" /></button>
                </span>
              ))}
            </div>
          )}

          <div className="flex-1 overflow-y-auto p-5 space-y-4">
            {messages.length === 0 && (
              <div className="py-16 text-center text-sm text-zeno-muted space-y-2">
                <div className="font-semibold text-zeno-ink">Ask anything — academics, coding, exams, B.Ed/D.El.Ed pedagogy, research, or career strategy.</div>
                <p className="text-xs">You can also attach PDFs, notes, or syllabi using the paperclip button below.</p>
              </div>
            )}
            {messages.map((m, idx) => (
              <div key={m.id} className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}>
                <div
                  className={`max-w-[88%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                    m.role === "user" ? "bg-zeno-accent text-white whitespace-pre-wrap" : "bg-zeno-elevated text-zeno-ink"
                  }`}
                >
                  {m.content ? renderFormattedText(m.content) : streaming ? "Thinking…" : ""}
                </div>
                {m.role === "assistant" && m.content && (
                  <div className="mt-1.5 flex flex-wrap items-center gap-3 px-1 text-[11px] text-zeno-muted">
                    {m.provider && <span className="font-medium">{m.provider} · {m.model}</span>}
                    {m.sources?.length > 0 && (
                      <span className="rounded bg-zeno-accent-soft px-1.5 py-0.5 text-[10px] text-zeno-accent">
                        Context: {m.sources.join(", ")}
                      </span>
                    )}
                    <button onClick={() => navigator.clipboard.writeText(m.content)} className="hover:text-zeno-ink inline-flex items-center gap-1"><Copy className="h-3 w-3" /> Copy</button>
                    {idx === messages.length - 1 && !streaming && (
                      <button onClick={regenerate} className="hover:text-zeno-ink inline-flex items-center gap-1"><RefreshCw className="h-3 w-3" /> Regenerate</button>
                    )}
                    {!m.id.startsWith("temp-") && !m.id.startsWith("regen-") && (
                      <>
                        <button onClick={() => sendFeedback(m.id, 1)} className={m.feedback === 1 ? "text-zeno-teal" : "hover:text-zeno-teal"} aria-label="Helpful"><ThumbsUp className="h-3 w-3" /></button>
                        <button onClick={() => sendFeedback(m.id, -1)} className={m.feedback === -1 ? "text-zeno-rose" : "hover:text-zeno-rose"} aria-label="Not helpful"><ThumbsDown className="h-3 w-3" /></button>
                      </>
                    )}
                  </div>
                )}
              </div>
            ))}
            {error && <div className="rounded-xl border border-zeno-rose/30 bg-zeno-rose/10 px-4 py-3 text-xs text-zeno-rose">{error}</div>}
          </div>

          <form onSubmit={send} className="border-t border-zeno-border p-3 flex items-center gap-2">
            <label className="cursor-pointer rounded-xl border border-zeno-border p-2.5 text-zeno-muted hover:text-zeno-accent hover:bg-zeno-elevated" title="Attach PDF, DOCX, TXT, MD, CSV">
              <Paperclip className="h-4 w-4" />
              <input type="file" className="hidden" onChange={uploadAttachment} accept=".pdf,.txt,.md,.csv,.json,.docx" />
            </label>
            <input
              className="zeno-input flex-1"
              placeholder="Ask ZENO AI Mentor anything…"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={streaming}
            />
            <button type="submit" disabled={streaming || !input.trim()} className="zeno-btn-primary shrink-0">
              <Send className="h-4 w-4" />
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
