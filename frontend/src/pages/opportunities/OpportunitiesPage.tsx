import React, { useEffect, useState } from "react";
import {
  Bell,
  Bookmark,
  BookmarkCheck,
  Calendar,
  CheckCircle2,
  ClipboardList,
  Download,
  ExternalLink,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { apiRequest, downloadWithAuth } from "../../api/client";
import { useAuth } from "../../contexts/AuthContext";

const APP_STATUSES = [
  { value: "interested", label: "Interested" },
  { value: "saved", label: "Saved" },
  { value: "application_started", label: "Application Started" },
  { value: "preparing", label: "Preparing" },
  { value: "applied", label: "Applied" },
  { value: "under_review", label: "Under Review" },
  { value: "shortlisted", label: "Shortlisted" },
  { value: "interview_scheduled", label: "Interview Scheduled" },
  { value: "selected", label: "Selected" },
  { value: "accepted", label: "Accepted" },
  { value: "rejected", label: "Rejected" },
  { value: "withdrawn", label: "Withdrawn" },
  { value: "expired", label: "Expired" },
];

const SOURCE_BADGES: Record<string, { label: string; cls: string }> = {
  official_portal: { label: "Official Portal", cls: "bg-zeno-teal/15 text-zeno-teal" },
  institution: { label: "Institution Published", cls: "bg-zeno-accent-soft text-zeno-accent" },
  teacher: { label: "Teacher Published", cls: "bg-zeno-accent-soft text-zeno-accent" },
  verified_feed: { label: "Verified Feed", cls: "bg-zeno-teal/15 text-zeno-teal" },
};

type TabKey = "discover" | "tracked" | "calendar" | "publish";

export function OpportunitiesPage() {
  const { user } = useAuth();
  const canPublish = user?.role === "teacher" || user?.role === "admin";
  const [tab, setTab] = useState<TabKey>("discover");

  const [categories, setCategories] = useState<{ code: string; label: string; count: number }[]>([]);
  const [domains, setDomains] = useState<{ code: string; name: string }[]>([]);
  const [opps, setOpps] = useState<any[]>([]);
  const [tracked, setTracked] = useState<{ bookmarked: any[]; applications: any[]; counts: Record<string, number> }>({
    bookmarked: [],
    applications: [],
    counts: {},
  });
  const [reminders, setReminders] = useState<any[]>([]);
  const [calendarEvents, setCalendarEvents] = useState<any[]>([]);
  const [myPublished, setMyPublished] = useState<any[]>([]);

  const [q, setQ] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [domainFilter, setDomainFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [sort, setSort] = useState("relevance");
  const [busy, setBusy] = useState(false);
  const [statusNote, setStatusNote] = useState("");
  const [error, setError] = useState("");

  // Application Tracker Modal state
  const [editingOpp, setEditingOpp] = useState<any>(null);
  const [appHistory, setAppHistory] = useState<any[]>([]);
  const [calView, setCalView] = useState<"list" | "month">("list");
  const [appForm, setAppForm] = useState({
    status: "interested",
    application_ref: "",
    custom_deadline: "",
    interview_date: "",
    next_step: "",
    notes: "",
    result_note: "",
    reminder_enabled: true,
    reminder_days_before: 3,
    sync_to_calendar: true,
  });

  // Publish Form state (Teacher / Admin only)
  const [pubForm, setPubForm] = useState({
    title: "",
    organization: user?.profile?.institution_name || "",
    opportunity_type: "college_event",
    country: user?.country || "India",
    domain_tags: [] as string[],
    education_levels: [] as string[],
    description: "",
    eligibility: "",
    required_qualifications: "",
    benefits: "",
    fee_or_stipend: "",
    location_or_mode: "Campus / Online",
    application_deadline: "",
    event_date: "",
    deadline_note: "",
    official_url: "",
    source_name: "",
    notify_enrolled_students: true,
  });

  const loadMeta = async () => {
    const [catRes, domRes] = await Promise.all([
      apiRequest("/opportunities/categories"),
      apiRequest("/careers/domains"),
    ]);
    setCategories(catRes.categories || []);
    setDomains(domRes.map((d: any) => ({ code: d.code, name: d.name })));
  };

  const loadDiscover = async () => {
    const params = new URLSearchParams();
    if (typeFilter) params.set("opportunity_type", typeFilter);
    if (domainFilter) params.set("domain", domainFilter);
    if (sourceFilter) params.set("source_type", sourceFilter);
    if (q.trim()) params.set("q", q.trim());
    if (sort) params.set("sort", sort);
    const res = await apiRequest(`/opportunities?${params.toString()}`);
    setOpps(res.opportunities || []);
  };

  const loadTracked = async () => {
    setTracked(await apiRequest("/opportunities/my/tracked"));
  };

  const loadCalendar = async () => {
    const [remRes, calRes] = await Promise.all([
      apiRequest("/opportunities/reminders?days_ahead=60"),
      apiRequest("/opportunities/calendar"),
    ]);
    setReminders(remRes.reminders || []);
    setCalendarEvents(calRes.events || []);
  };

  const loadPublished = async () => {
    if (!canPublish) return;
    setMyPublished(await apiRequest("/opportunities/published/mine"));
  };

  useEffect(() => {
    loadMeta().catch(() => {});
  }, []);

  useEffect(() => {
    loadDiscover().catch((e) => setError(e.message));
  }, [typeFilter, domainFilter, sourceFilter, sort]);

  useEffect(() => {
    if (tab === "tracked") loadTracked().catch(() => {});
    if (tab === "calendar") loadCalendar().catch(() => {});
    if (tab === "publish") loadPublished().catch(() => {});
  }, [tab]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    loadDiscover().catch((err) => setError(err.message));
  };

  const refreshDiscovery = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await apiRequest("/opportunities/discover/refresh", { method: "POST" });
      setStatusNote(res.notice);
      await Promise.all([loadMeta(), loadDiscover()]);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const toggleBookmark = async (opp: any) => {
    setError("");
    try {
      await apiRequest(`/opportunities/${opp.id}/bookmark`, {
        method: opp.is_bookmarked ? "DELETE" : "POST",
      });
      await loadDiscover();
      if (tab === "tracked") await loadTracked();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const openTrackerModal = async (opp: any) => {
    setEditingOpp(opp);
    setAppHistory([]);
    setAppForm({
      status: opp.application?.status || "interested",
      application_ref: opp.application?.application_ref || "",
      custom_deadline: opp.application?.custom_deadline || opp.application_deadline || "",
      interview_date: opp.application?.interview_date || "",
      next_step: opp.application?.next_step || "",
      notes: opp.application?.notes || "",
      result_note: opp.application?.result_note || "",
      reminder_enabled: opp.application?.reminder_enabled ?? true,
      reminder_days_before: opp.application?.reminder_days_before ?? 3,
      sync_to_calendar: true,
    });
    if (opp.application) {
      try {
        setAppHistory(await apiRequest(`/opportunities/${opp.id}/history`));
      } catch {
        setAppHistory([]);
      }
    }
  };

  const saveApplication = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingOpp) return;
    setBusy(true);
    setError("");
    try {
      await apiRequest(`/opportunities/${editingOpp.id}/application`, {
        method: "PUT",
        body: JSON.stringify({
          ...appForm,
          custom_deadline: appForm.custom_deadline || null,
          interview_date: appForm.interview_date || null,
          reminder_days_before: Number(appForm.reminder_days_before) || 3,
        }),
      });
      setStatusNote(`Saved tracking status for "${editingOpp.title}".`);
      setEditingOpp(null);
      await Promise.all([loadDiscover(), loadTracked(), loadCalendar()]);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const syncReminders = async () => {
    setBusy(true);
    try {
      const res = await apiRequest("/opportunities/reminders/sync?days_ahead=30", { method: "POST" });
      setStatusNote(`Checked ${res.reminders_found} upcoming deadline(s); created ${res.notifications_created} new notification(s).`);
      await loadCalendar();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const exportIcs = async () => {
    try {
      await downloadWithAuth("/opportunities/calendar/export.ics", "zeno-deadlines.ics");
      setStatusNote("Downloaded zeno-deadlines.ics — import into Google Calendar, Outlook, or Apple Calendar.");
    } catch (err: any) {
      setError(err.message);
    }
  };

  const togglePubDomain = (code: string) => {
    setPubForm((prev) => ({
      ...prev,
      domain_tags: prev.domain_tags.includes(code)
        ? prev.domain_tags.filter((c) => c !== code)
        : [...prev.domain_tags, code],
    }));
  };

  const handlePublish = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    setStatusNote("");
    try {
      const res = await apiRequest("/opportunities", {
        method: "POST",
        body: JSON.stringify({
          ...pubForm,
          application_deadline: pubForm.application_deadline || null,
          event_date: pubForm.event_date || null,
        }),
      });
      setStatusNote(
        `Published "${res.title}" (${res.verification_status.replace(/_/g, " ")})` +
          (res.notified_students ? ` · Notified ${res.notified_students} enrolled student(s).` : ".")
      );
      setPubForm({
        ...pubForm,
        title: "",
        description: "",
        eligibility: "",
        required_qualifications: "",
        benefits: "",
        fee_or_stipend: "",
        application_deadline: "",
        event_date: "",
        deadline_note: "",
        official_url: "",
        source_name: "",
      });
      await Promise.all([loadPublished(), loadDiscover(), loadMeta()]);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const deletePublished = async (id: string) => {
    if (!window.confirm("Delete this published opportunity?")) return;
    await apiRequest(`/opportunities/${id}`, { method: "DELETE" });
    await Promise.all([loadPublished(), loadDiscover(), loadMeta()]);
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-zeno-accent">
            Smart Opportunity Intelligence
          </p>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight mt-1">
            Global Opportunities &amp; Deadlines
          </h1>
          <p className="text-sm text-zeno-muted mt-1">
            Verified official portals and institution-published hackathons, scholarships, internships, workshops, conferences, research &amp; exams.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={exportIcs} className="zeno-btn-secondary py-2 text-xs">
            <Download className="h-4 w-4" /> Export .ics
          </button>
          <button onClick={refreshDiscovery} disabled={busy} className="zeno-btn-primary py-2 text-xs">
            <RefreshCw className={`h-4 w-4 ${busy ? "animate-spin" : ""}`} /> Verify sources
          </button>
        </div>
      </div>

      {statusNote && (
        <div className="rounded-xl border border-zeno-teal/30 bg-zeno-teal/10 px-4 py-3 text-xs text-zeno-teal font-medium">
          {statusNote}
        </div>
      )}
      {error && (
        <div className="rounded-xl border border-zeno-rose/30 bg-zeno-rose/10 px-4 py-3 text-xs text-zeno-rose font-medium">
          {error}
        </div>
      )}

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-zeno-border pb-3">
        {[
          { key: "discover", label: "Discover", icon: Search },
          { key: "tracked", label: "Saved & Tracker", icon: ClipboardList },
          { key: "calendar", label: "Deadline Calendar", icon: Calendar },
          ...(canPublish ? [{ key: "publish", label: "Publish & Manage", icon: Plus }] : []),
        ].map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            onClick={() => setTab(key as TabKey)}
            className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition ${
              tab === key
                ? "bg-zeno-accent text-white"
                : "border border-zeno-border bg-zeno-surface text-zeno-muted hover:text-zeno-ink"
            }`}
          >
            <Icon className="h-3.5 w-3.5" /> {label}
          </button>
        ))}
      </div>

      {/* ================= DISCOVER TAB ================= */}
      {tab === "discover" && (
        <div className="space-y-5">
          {/* Search & Filters */}
          <form onSubmit={handleSearch} className="zeno-card p-4 grid sm:grid-cols-2 lg:grid-cols-5 gap-3">
            <div className="relative lg:col-span-2">
              <Search className="absolute left-3 top-3 h-4 w-4 text-zeno-muted" />
              <input
                className="zeno-input pl-9"
                placeholder="Search CTET, GSoC, scholarship, hackathon, UPSC…"
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
            </div>
            <select className="zeno-input" value={domainFilter} onChange={(e) => setDomainFilter(e.target.value)}>
              <option value="">All education domains</option>
              {domains.map((d) => (
                <option key={d.code} value={d.code}>{d.name}</option>
              ))}
            </select>
            <select className="zeno-input" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
              <option value="">All verified sources</option>
              <option value="official_portal">Official Portals</option>
              <option value="teacher">Teacher Published</option>
              <option value="institution">Institution Published</option>
            </select>
            <select className="zeno-input" value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="relevance">Sort: Best Match</option>
              <option value="deadline">Sort: Deadline Soonest</option>
              <option value="verified">Sort: Last Verified</option>
              <option value="title">Sort: A–Z</option>
            </select>
          </form>

          {/* Category Pills */}
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => setTypeFilter("")}
              className={`rounded-full px-3 py-1.5 text-xs font-semibold transition ${
                typeFilter === "" ? "bg-zeno-accent text-white" : "bg-zeno-elevated text-zeno-muted hover:text-zeno-ink"
              }`}
            >
              All ({categories.reduce((acc, c) => acc + c.count, 0)})
            </button>
            {categories.map((c) => (
              <button
                key={c.code}
                onClick={() => setTypeFilter(c.code)}
                className={`rounded-full px-3 py-1.5 text-xs font-semibold transition ${
                  typeFilter === c.code ? "bg-zeno-accent text-white" : "bg-zeno-elevated text-zeno-muted hover:text-zeno-ink"
                }`}
              >
                {c.label} ({c.count})
              </button>
            ))}
          </div>

          {opps.length === 0 ? (
            <div className="zeno-card p-8 text-center space-y-2">
              <div className="text-sm font-bold">No opportunities match your current filter.</div>
              <p className="text-xs text-zeno-muted">
                {typeFilter === "college_event"
                  ? "No college events have been published yet. Teachers and institution admins can publish verified campus events in the Publish & Manage tab."
                  : "Try clearing a filter or broadening your search query. ZENO never fabricates opportunities."}
              </p>
            </div>
          ) : (
            <div className="grid sm:grid-cols-2 gap-4">
              {opps.map((o) => {
                const srcBadge = SOURCE_BADGES[o.source_type] || SOURCE_BADGES.official_portal;
                return (
                  <div key={o.id} className="zeno-card p-5 flex flex-col justify-between gap-4">
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[10px]">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="rounded bg-zeno-accent-soft px-2 py-0.5 font-bold uppercase text-zeno-accent">
                            {o.opportunity_type.replace(/_/g, " ")}
                          </span>
                          <span className={`rounded px-2 py-0.5 font-semibold uppercase inline-flex items-center gap-1 ${srcBadge.cls}`}>
                            <ShieldCheck className="h-3 w-3" /> {srcBadge.label}
                          </span>
                        </div>
                        <span className="text-zeno-muted font-medium">{o.country}</span>
                      </div>

                      <h3 className="font-bold text-base leading-snug">{o.title}</h3>
                      <div className="text-xs font-medium text-zeno-muted">
                        {o.organization} · {o.location_or_mode}
                      </div>

                      {o.match_reasons?.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-0.5">
                          {o.match_reasons.map((r: string) => (
                            <span key={r} className="rounded-full border border-zeno-teal/30 bg-zeno-teal/10 px-2 py-0.5 text-[10px] font-semibold text-zeno-teal">
                              {r}
                            </span>
                          ))}
                        </div>
                      )}

                      <p className="text-xs text-zeno-muted line-clamp-3">{o.description || o.eligibility}</p>
                      <div className="text-[11px] text-zeno-ink">
                        <span className="font-semibold">Eligibility:</span> {o.eligibility}
                      </div>
                      <div className="text-[11px] font-medium text-zeno-amber">
                        {o.effective_deadline
                          ? `Deadline: ${o.effective_deadline}${o.days_until_deadline !== null && o.days_until_deadline >= 0 ? ` (${o.days_until_deadline}d left)` : ""}`
                          : o.deadline_note}
                      </div>
                    </div>

                    <div className="space-y-2.5 pt-3 border-t border-zeno-border">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-[10px] text-zeno-muted">
                          Source: {o.source_name} · Verified: {o.last_verified_date || "Check portal"}
                        </span>
                        <a
                          href={o.official_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-xs font-semibold text-zeno-accent inline-flex items-center gap-1 hover:underline"
                        >
                          Official link <ExternalLink className="h-3 w-3" />
                        </a>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          onClick={() => toggleBookmark(o)}
                          className={`zeno-btn-secondary py-1.5 px-3 text-xs ${o.is_bookmarked ? "border-zeno-accent text-zeno-accent bg-zeno-accent-soft" : ""}`}
                        >
                          {o.is_bookmarked ? <BookmarkCheck className="h-3.5 w-3.5" /> : <Bookmark className="h-3.5 w-3.5" />}
                          {o.is_bookmarked ? "Saved" : "Save"}
                        </button>
                        <button onClick={() => openTrackerModal(o)} className="zeno-btn-primary py-1.5 px-3 text-xs">
                          <ClipboardList className="h-3.5 w-3.5" />
                          {o.application ? `Tracked: ${o.application.status}` : "Track & Remind"}
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* ================= TRACKED TAB ================= */}
      {tab === "tracked" && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="zeno-card p-4">
              <div className="text-[11px] font-semibold uppercase text-zeno-muted">Bookmarked</div>
              <div className="text-2xl font-extrabold mt-1">{tracked.bookmarked.length}</div>
            </div>
            <div className="zeno-card p-4">
              <div className="text-[11px] font-semibold uppercase text-zeno-muted">Preparing</div>
              <div className="text-2xl font-extrabold mt-1">{tracked.counts?.preparing || 0}</div>
            </div>
            <div className="zeno-card p-4">
              <div className="text-[11px] font-semibold uppercase text-zeno-muted">Applied</div>
              <div className="text-2xl font-extrabold mt-1">{tracked.counts?.applied || 0}</div>
            </div>
            <div className="zeno-card p-4">
              <div className="text-[11px] font-semibold uppercase text-zeno-muted">Shortlisted / Accepted</div>
              <div className="text-2xl font-extrabold mt-1">
                {(tracked.counts?.shortlisted || 0) + (tracked.counts?.accepted || 0)}
              </div>
            </div>
          </div>

          <div className="zeno-card p-5 space-y-3">
            <h2 className="font-bold text-sm">Tracked Applications</h2>
            {tracked.applications.length === 0 ? (
              <p className="text-xs text-zeno-muted">No tracked applications yet. Click &ldquo;Track &amp; Remind&rdquo; on any opportunity in Discover.</p>
            ) : (
              <div className="space-y-2.5">
                {tracked.applications.map((o) => (
                  <div key={o.id} className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-xl border border-zeno-border p-4 text-xs">
                    <div className="space-y-1">
                      <div className="font-bold text-sm">{o.title}</div>
                      <div className="text-zeno-muted">{o.organization} · Status: <strong className="uppercase text-zeno-accent">{o.application.status}</strong></div>
                      {o.effective_deadline && <div className="text-zeno-amber font-medium">Deadline: {o.effective_deadline}</div>}
                      {o.application.next_step && <div className="text-zeno-ink">Next step: {o.application.next_step}</div>}
                    </div>
                    <div className="flex gap-2">
                      <button onClick={() => openTrackerModal(o)} className="zeno-btn-secondary py-1.5 px-3 text-xs">Edit</button>
                      <a href={o.official_url} target="_blank" rel="noreferrer" className="zeno-btn-primary py-1.5 px-3 text-xs">
                        Portal <ExternalLink className="h-3 w-3" />
                      </a>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="zeno-card p-5 space-y-3">
            <h2 className="font-bold text-sm">Saved Bookmarks</h2>
            {tracked.bookmarked.length === 0 ? (
              <p className="text-xs text-zeno-muted">No bookmarks yet.</p>
            ) : (
              <div className="grid sm:grid-cols-2 gap-3">
                {tracked.bookmarked.map((o) => (
                  <div key={o.id} className="rounded-xl border border-zeno-border p-3.5 flex items-center justify-between gap-3 text-xs">
                    <div className="min-w-0">
                      <div className="font-bold truncate">{o.title}</div>
                      <div className="text-zeno-muted truncate">{o.organization}</div>
                    </div>
                    <div className="flex gap-2 shrink-0">
                      <button onClick={() => openTrackerModal(o)} className="text-zeno-accent font-semibold">Track</button>
                      <button onClick={() => toggleBookmark(o)} className="text-zeno-muted hover:text-zeno-rose">Remove</button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ================= CALENDAR TAB ================= */}
      {tab === "calendar" && (
        <div className="grid lg:grid-cols-2 gap-6">
          <div className="zeno-card p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="font-bold text-sm flex items-center gap-2">
                <Bell className="h-4 w-4 text-zeno-amber" /> Upcoming Deadline Reminders
              </h2>
              <button onClick={syncReminders} disabled={busy} className="zeno-btn-secondary py-1.5 px-3 text-xs">
                Notify me
              </button>
            </div>
            {reminders.length === 0 ? (
              <p className="text-xs text-zeno-muted">
                No dated reminders in the next 60 days. Track an opportunity and enter its verified deadline from the official portal to activate automatic reminders.
              </p>
            ) : (
              <div className="space-y-2.5">
                {reminders.map((r) => (
                  <div key={r.opportunity_id} className="rounded-xl border border-zeno-border p-3.5 text-xs flex items-center justify-between gap-3">
                    <div>
                      <div className="font-bold text-sm">{r.title}</div>
                      <div className="text-zeno-muted">{r.organization} · Status: {r.status}</div>
                    </div>
                    <span className={`rounded-full px-2.5 py-1 font-bold shrink-0 ${r.urgency === "urgent" ? "bg-zeno-rose/15 text-zeno-rose" : "bg-zeno-amber/15 text-zeno-amber"}`}>
                      {r.days_left}d left
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="zeno-card p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="font-bold text-sm flex items-center gap-2">
                <Calendar className="h-4 w-4 text-zeno-accent" /> Synced Calendar Events
              </h2>
              <div className="flex gap-1.5">
                <button onClick={() => setCalView(calView === "list" ? "month" : "list")} className="zeno-btn-secondary py-1.5 px-3 text-xs">
                  {calView === "list" ? "Month view" : "List view"}
                </button>
                <button onClick={exportIcs} className="zeno-btn-primary py-1.5 px-3 text-xs">
                  <Download className="h-3.5 w-3.5" /> .ics
                </button>
              </div>
            </div>
            <p className="text-[11px] text-zeno-muted">
              Combines tracked opportunity deadlines, interviews, and academic exam dates. Import the downloaded <code>.ics</code> file into Google Calendar, Outlook, or Apple Calendar.
            </p>
            {calView === "month" ? (() => {
              const now = new Date();
              const year = now.getFullYear();
              const month = now.getMonth();
              const daysInMonth = new Date(year, month + 1, 0).getDate();
              const firstDow = new Date(year, month, 1).getDay();
              const prefix = `${year}-${String(month + 1).padStart(2, "0")}`;
              const byDay: Record<number, any[]> = {};
              for (const ev of calendarEvents) {
                if (ev.event_date?.startsWith(prefix)) {
                  const d = Number(ev.event_date.slice(8, 10));
                  byDay[d] = [...(byDay[d] || []), ev];
                }
              }
              return (
                <div className="space-y-2">
                  <div className="text-xs font-bold text-center">{now.toLocaleString(undefined, { month: "long", year: "numeric" })}</div>
                  <div className="grid grid-cols-7 gap-1 text-[10px] text-center font-semibold text-zeno-muted">
                    {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((d) => <div key={d}>{d}</div>)}
                  </div>
                  <div className="grid grid-cols-7 gap-1">
                    {Array.from({ length: firstDow }).map((_, i) => <div key={`b-${i}`} className="h-12" />)}
                    {Array.from({ length: daysInMonth }).map((_, idx) => {
                      const day = idx + 1;
                      const dayEvs = byDay[day] || [];
                      return (
                        <div key={day} className={`h-12 rounded-lg border p-1 text-[10px] overflow-hidden ${dayEvs.length ? "border-zeno-accent bg-zeno-accent-soft" : "border-zeno-border"}`}>
                          <div className="font-bold">{day}</div>
                          {dayEvs.slice(0, 1).map((ev) => (
                            <div key={ev.id} className="truncate text-[9px] text-zeno-accent">{ev.title}</div>
                          ))}
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })() : calendarEvents.length === 0 ? (
              <p className="text-xs text-zeno-muted">No synced dates yet.</p>
            ) : (
              <div className="space-y-2">
                {calendarEvents.map((ev) => (
                  <div key={ev.id} className="flex items-center justify-between border-b border-zeno-border pb-2 text-xs">
                    <div>
                      <div className="font-semibold">{ev.title}</div>
                      <div className="text-zeno-muted capitalize">{ev.event_type} · {ev.source.replace(/_/g, " ")}</div>
                    </div>
                    <span className="font-mono font-semibold text-zeno-accent">{ev.event_date}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ================= PUBLISH TAB (TEACHER / ADMIN) ================= */}
      {tab === "publish" && canPublish && (
        <div className="grid lg:grid-cols-5 gap-6">
          <form onSubmit={handlePublish} className="lg:col-span-3 zeno-card p-6 space-y-4">
            <h2 className="font-bold text-base">Publish Verified Opportunity / College Event</h2>
            <p className="text-xs text-zeno-muted">
              Items published here carry your verified <strong>{user?.role === "admin" ? "Institution Published" : "Teacher Published"}</strong> provenance tag and official source link.
            </p>
            <div className="grid sm:grid-cols-2 gap-3">
              <div>
                <label className="zeno-label">Title</label>
                <input className="zeno-input" required value={pubForm.title} onChange={(e) => setPubForm({ ...pubForm, title: e.target.value })} placeholder="Annual Science Symposium 2027" />
              </div>
              <div>
                <label className="zeno-label">Category</label>
                <select className="zeno-input" value={pubForm.opportunity_type} onChange={(e) => setPubForm({ ...pubForm, opportunity_type: e.target.value })}>
                  {categories.map((c) => <option key={c.code} value={c.code}>{c.label}</option>)}
                </select>
              </div>
            </div>
            <div className="grid sm:grid-cols-2 gap-3">
              <div>
                <label className="zeno-label">Organization / Institution</label>
                <input className="zeno-input" required value={pubForm.organization} onChange={(e) => setPubForm({ ...pubForm, organization: e.target.value })} placeholder="Department / University name" />
              </div>
              <div>
                <label className="zeno-label">Official Source Link (https://)</label>
                <input className="zeno-input" type="url" required value={pubForm.official_url} onChange={(e) => setPubForm({ ...pubForm, official_url: e.target.value })} placeholder="https://college.edu/events/symposium" />
              </div>
            </div>
            <div className="grid sm:grid-cols-3 gap-3">
              <div>
                <label className="zeno-label">Application Deadline</label>
                <input className="zeno-input" type="date" value={pubForm.application_deadline} onChange={(e) => setPubForm({ ...pubForm, application_deadline: e.target.value })} />
              </div>
              <div>
                <label className="zeno-label">Event Date (Optional)</label>
                <input className="zeno-input" type="date" value={pubForm.event_date} onChange={(e) => setPubForm({ ...pubForm, event_date: e.target.value })} />
              </div>
              <div>
                <label className="zeno-label">Mode / Location</label>
                <input className="zeno-input" value={pubForm.location_or_mode} onChange={(e) => setPubForm({ ...pubForm, location_or_mode: e.target.value })} placeholder="Hybrid / Campus Hall" />
              </div>
            </div>
            <div>
              <label className="zeno-label">Description</label>
              <textarea className="zeno-input min-h-[70px]" value={pubForm.description} onChange={(e) => setPubForm({ ...pubForm, description: e.target.value })} placeholder="What students will learn, build, or compete for…" />
            </div>
            <div>
              <label className="zeno-label">Eligibility &amp; Required Qualifications</label>
              <input className="zeno-input" value={pubForm.eligibility} onChange={(e) => setPubForm({ ...pubForm, eligibility: e.target.value })} placeholder="e.g. Enrolled B.Ed / D.El.Ed / Undergraduate students" />
            </div>
            <div>
              <label className="zeno-label">Relevant Education Domains</label>
              <div className="flex flex-wrap gap-1.5">
                {domains.map((d) => (
                  <button
                    key={d.code}
                    type="button"
                    onClick={() => togglePubDomain(d.code)}
                    className={`rounded-full px-2.5 py-1 text-[10px] font-semibold transition ${
                      pubForm.domain_tags.includes(d.code)
                        ? "bg-zeno-accent text-white"
                        : "bg-zeno-elevated text-zeno-muted"
                    }`}
                  >
                    {d.name.split(" (")[0]}
                  </button>
                ))}
              </div>
            </div>
            <label className="flex items-center gap-2 text-xs text-zeno-muted">
              <input
                type="checkbox"
                checked={pubForm.notify_enrolled_students}
                onChange={(e) => setPubForm({ ...pubForm, notify_enrolled_students: e.target.checked })}
              />
              Notify enrolled classroom / institution students automatically
            </label>
            <button type="submit" disabled={busy} className="zeno-btn-primary w-full">
              {busy ? "Publishing…" : "Publish opportunity"}
            </button>
          </form>

          <div className="lg:col-span-2 zeno-card p-5 space-y-3">
            <h2 className="font-bold text-sm">Your Published Opportunities ({myPublished.length})</h2>
            {myPublished.length === 0 ? (
              <p className="text-xs text-zeno-muted">You haven&apos;t published any opportunities yet.</p>
            ) : (
              <div className="space-y-2.5">
                {myPublished.map((p) => (
                  <div key={p.id} className="rounded-xl border border-zeno-border p-3.5 text-xs space-y-1.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="font-bold text-sm">{p.title}</div>
                      <button onClick={() => deletePublished(p.id)} className="text-zeno-muted hover:text-zeno-rose" aria-label="Delete published opportunity">
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                    <div className="text-zeno-muted capitalize">{p.opportunity_type.replace(/_/g, " ")} · {p.deadline_note}</div>
                    <a href={p.official_url} target="_blank" rel="noreferrer" className="text-zeno-accent hover:underline inline-flex items-center gap-1">
                      Source <ExternalLink className="h-3 w-3" />
                    </a>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ================= TRACK / REMINDER MODAL ================= */}
      {editingOpp && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm">
          <form onSubmit={saveApplication} className="zeno-card w-full max-w-md p-6 space-y-4">
            <div>
              <div className="text-[11px] font-bold uppercase text-zeno-accent">Application Tracker &amp; Reminder</div>
              <h3 className="text-lg font-bold mt-0.5">{editingOpp.title}</h3>
            </div>
            <div>
              <label className="zeno-label">Application Status</label>
              <select className="zeno-input" value={appForm.status} onChange={(e) => setAppForm({ ...appForm, status: e.target.value })}>
                {APP_STATUSES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="zeno-label">Verified Deadline</label>
                <input className="zeno-input" type="date" value={appForm.custom_deadline} onChange={(e) => setAppForm({ ...appForm, custom_deadline: e.target.value })} />
              </div>
              <div>
                <label className="zeno-label">Interview Date (Optional)</label>
                <input className="zeno-input" type="date" value={appForm.interview_date} onChange={(e) => setAppForm({ ...appForm, interview_date: e.target.value })} />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="zeno-label">Application Reference ID</label>
                <input className="zeno-input" placeholder="e.g. APP-2026-8412" value={appForm.application_ref} onChange={(e) => setAppForm({ ...appForm, application_ref: e.target.value })} />
              </div>
              <div>
                <label className="zeno-label">Result Note</label>
                <input className="zeno-input" placeholder="Pending / Selected / Waitlist" value={appForm.result_note} onChange={(e) => setAppForm({ ...appForm, result_note: e.target.value })} />
              </div>
            </div>
            {appHistory.length > 0 && (
              <div className="rounded-xl bg-zeno-elevated p-3 space-y-1 text-[11px] max-h-28 overflow-y-auto">
                <div className="font-bold uppercase text-zeno-muted">Status History</div>
                {appHistory.map((h, i) => (
                  <div key={i}>{h.old_status ? `${h.old_status} → ` : ""}<strong className="text-zeno-accent">{h.new_status}</strong> · {new Date(h.created_at).toLocaleDateString()}</div>
                ))}
              </div>
            )}
            <div>
              <label className="zeno-label">Next Step</label>
              <input className="zeno-input" placeholder="e.g. Gather transcript & submit before 5 PM" value={appForm.next_step} onChange={(e) => setAppForm({ ...appForm, next_step: e.target.value })} />
            </div>
            <div>
              <label className="zeno-label">Notes</label>
              <textarea className="zeno-input min-h-[64px]" value={appForm.notes} onChange={(e) => setAppForm({ ...appForm, notes: e.target.value })} placeholder="Registration ID, documents needed…" />
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={appForm.reminder_enabled} onChange={(e) => setAppForm({ ...appForm, reminder_enabled: e.target.checked })} />
                Enable reminder
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={appForm.sync_to_calendar} onChange={(e) => setAppForm({ ...appForm, sync_to_calendar: e.target.checked })} />
                Sync to calendar
              </label>
            </div>
            {appForm.reminder_enabled && (
              <div>
                <label className="zeno-label">Remind me days before deadline</label>
                <input className="zeno-input" type="number" min={0} max={90} value={appForm.reminder_days_before} onChange={(e) => setAppForm({ ...appForm, reminder_days_before: Number(e.target.value) })} />
              </div>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setEditingOpp(null)} className="zeno-btn-secondary">Cancel</button>
              <button type="submit" disabled={busy} className="zeno-btn-primary">
                <CheckCircle2 className="h-4 w-4" /> Save
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
