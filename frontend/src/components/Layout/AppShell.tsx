import React, { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Award,
  Bell,
  BookOpen,
  Compass,
  FileText,
  Globe,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  Newspaper,
  Settings,
  Shield,
  Sparkles,
  Sun,
  Users,
  X,
} from "lucide-react";
import { apiRequest } from "../../api/client";
import { useAuth } from "../../contexts/AuthContext";
import { useTheme } from "../../contexts/ThemeContext";

const NAV_BY_ROLE: Record<string, { label: string; to: string; icon: React.ComponentType<{ className?: string }> }[]> = {
  student: [
    { label: "Dashboard", to: "/", icon: LayoutDashboard },
    { label: "Today's Mission", to: "/today", icon: Sparkles },
    { label: "Career Roadmap", to: "/roadmap", icon: Compass },
    { label: "AI Mentor", to: "/mentor", icon: MessageSquare },
    { label: "Academics & Docs", to: "/academics", icon: BookOpen },
    { label: "Assessments & Skills", to: "/assessments", icon: Award },
    { label: "Portfolio & Resume", to: "/portfolio", icon: FileText },
    { label: "News & Intel", to: "/news", icon: Newspaper },
    { label: "Opportunities", to: "/opportunities", icon: Globe },
    { label: "ZENO Network", to: "/network", icon: Users },
    { label: "Settings & Privacy", to: "/settings", icon: Settings },
  ],
  teacher: [
    { label: "Teacher Overview", to: "/teacher", icon: LayoutDashboard },
    { label: "Classrooms", to: "/teacher/classrooms", icon: BookOpen },
    { label: "CBT Examinations", to: "/teacher/exams", icon: Award },
    { label: "Opportunities", to: "/opportunities", icon: Globe },
    { label: "ZENO Network", to: "/network", icon: Users },
    { label: "News & Intel", to: "/news", icon: Newspaper },
    { label: "Settings & Privacy", to: "/settings", icon: Settings },
  ],
  admin: [
    { label: "Admin Console", to: "/admin", icon: Shield },
    { label: "Opportunities", to: "/opportunities", icon: Globe },
    { label: "News & Intel", to: "/news", icon: Newspaper },
    { label: "Settings & Privacy", to: "/settings", icon: Settings },
  ],
  parent: [
    { label: "Guardian View", to: "/parent", icon: Users },
    { label: "Settings & Privacy", to: "/settings", icon: Settings },
  ],
};

export function AppShell() {
  const { user, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const navigate = useNavigate();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifs, setNotifs] = useState<any[]>([]);

  const loadNotifs = async () => {
    try {
      setNotifs(await apiRequest("/notifications"));
    } catch {
      /* silent */
    }
  };

  useEffect(() => {
    if (user) loadNotifs();
  }, [user?.id]);

  if (!user) return null;
  const items = NAV_BY_ROLE[user.role] || NAV_BY_ROLE.student;
  const unreadCount = notifs.filter((n) => !n.is_read).length;

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  const navContent = (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-5 py-5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-zeno-accent text-white font-extrabold tracking-tight text-sm shadow-sm">
            Z
          </div>
          <div>
            <div className="text-base font-extrabold tracking-tight leading-none">ZENO</div>
            <div className="mt-0.5 text-[10px] font-medium uppercase tracking-widest text-zeno-muted">
              {user.role} workspace
            </div>
          </div>
        </div>
        <button className="lg:hidden p-1 text-zeno-muted" onClick={() => setDrawerOpen(false)} aria-label="Close navigation">
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto px-3 pb-4">
        {items.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/" || item.to === "/teacher" || item.to === "/admin" || item.to === "/parent"}
              onClick={() => setDrawerOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? "bg-zeno-accent-soft text-zeno-accent font-semibold"
                    : "text-zeno-muted hover:bg-zeno-elevated hover:text-zeno-ink"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span className="truncate">{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t border-zeno-border p-4 space-y-3">
        <div className="flex items-center justify-between">
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold">{user.full_name}</div>
            <div className="truncate text-xs text-zeno-muted">{user.email}</div>
            {(user as any).zeno_id && (
              <div className="mt-0.5 text-[10px] font-mono font-bold text-zeno-accent">{(user as any).zeno_id}</div>
            )}
          </div>
          <div className="flex items-center gap-1">
            <button
              onClick={() => { setNotifOpen(!notifOpen); loadNotifs(); }}
              className="relative rounded-lg border border-zeno-border p-2 text-zeno-muted hover:bg-zeno-elevated hover:text-zeno-ink"
              aria-label="Notifications"
            >
              <Bell className="h-4 w-4" />
              {unreadCount > 0 && (
                <span className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-zeno-rose text-[9px] font-bold text-white">
                  {unreadCount > 9 ? "9+" : unreadCount}
                </span>
              )}
            </button>
            <button
              onClick={toggle}
              className="rounded-lg border border-zeno-border p-2 text-zeno-muted hover:bg-zeno-elevated hover:text-zeno-ink"
              aria-label="Toggle theme"
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </div>
        {notifOpen && (
          <div className="rounded-xl border border-zeno-border bg-zeno-bg p-2.5 space-y-2 max-h-56 overflow-y-auto text-[11px]">
            <div className="flex items-center justify-between px-1">
              <span className="font-bold uppercase text-zeno-muted">Notifications</span>
              {unreadCount > 0 && (
                <button
                  onClick={async () => { await apiRequest("/notifications/mark-all-read", { method: "POST" }); loadNotifs(); }}
                  className="text-zeno-accent font-semibold"
                >
                  Mark all read
                </button>
              )}
            </div>
            {notifs.length === 0 ? (
              <div className="text-zeno-muted px-1 py-2">All caught up.</div>
            ) : (
              notifs.slice(0, 8).map((n) => (
                <div key={n.id} className={`rounded-lg p-2 ${n.is_read ? "text-zeno-muted" : "bg-zeno-surface border border-zeno-border"}`}>
                  <div className="font-semibold text-zeno-ink">{n.title}</div>
                  {n.body && <div className="mt-0.5 line-clamp-2">{n.body}</div>}
                </div>
              ))
            )}
          </div>
        )}
        <button
          onClick={handleLogout}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-zeno-border px-3 py-2 text-xs font-semibold text-zeno-muted hover:bg-zeno-elevated hover:text-zeno-rose transition"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign out
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-zeno-bg text-zeno-ink">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 border-r border-zeno-border bg-zeno-surface sticky top-0 h-screen">
        {navContent}
      </aside>

      {/* Mobile Drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-black/40 backdrop-blur-sm" onClick={() => setDrawerOpen(false)} />
          <aside className="relative z-10 w-72 max-w-[82vw] bg-zeno-surface border-r border-zeno-border h-full">
            {navContent}
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="lg:hidden sticky top-0 z-30 flex items-center justify-between border-b border-zeno-border bg-zeno-surface/90 backdrop-blur px-4 py-3">
          <button onClick={() => setDrawerOpen(true)} className="p-1.5 rounded-lg border border-zeno-border" aria-label="Open menu">
            <Menu className="h-5 w-5" />
          </button>
          <span className="font-extrabold tracking-tight text-sm">ZENO</span>
          <button onClick={toggle} className="p-1.5 rounded-lg border border-zeno-border" aria-label="Toggle theme">
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </header>
        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-10 lg:py-8 max-w-6xl w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
