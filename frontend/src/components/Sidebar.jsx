import {
  Bot,
  BriefcaseBusiness,
  ChartNoAxesCombined,
  CalendarDays,
  ListChecks,
  FilePenLine,
  FileSearch,
  LayoutDashboard,
  LogOut,
  BellRing,
  Sparkles,
  Target,
  UserRound,
  X,
} from "lucide-react";
import { useEffect, useRef } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";

const navigation = [
  { label: "Dashboard", path: "/dashboard", icon: LayoutDashboard },
  { label: "Resume Analyzer", path: "/resume-analyzer", icon: FileSearch },
  { label: "Cover Letters", path: "/cover-letters", icon: FilePenLine },
  { label: "Job Search", path: "/job-search", icon: BriefcaseBusiness },
  { label: "Job Recommendations", path: "/job-recommendations", icon: Target },
  { label: "AI Agent", path: "/ai-agent", icon: Bot },
  { label: "Applications", path: "/applications", icon: ListChecks },
  { label: "Interviews", path: "/interviews", icon: CalendarDays },
  { label: "Reminders", path: "/reminders", icon: BellRing },
  { label: "Analytics", path: "/analytics", icon: ChartNoAxesCombined },
];

export default function Sidebar({ isOpen, onNavigate }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const closeButtonRef = useRef(null);
  const initials = user?.full_name
    ?.trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();

  useEffect(() => {
    if (isOpen) closeButtonRef.current?.focus();
  }, [isOpen]);

  function handleLogout() {
    logout();
    onNavigate();
    navigate("/login", { replace: true });
  }

  return (
    <aside
      className={`fixed inset-y-0 left-0 z-40 flex w-[min(84vw,280px)] flex-col overflow-y-auto border-r border-white/[0.07] bg-[#101019] px-4 py-5 transition-transform duration-200 md:w-[260px] md:translate-x-0 ${
        isOpen ? "visible translate-x-0" : "-translate-x-full invisible md:visible"
      }`}
      id="workspace-navigation"
      aria-label="Workspace navigation"
    >
      <div className="flex items-center justify-between px-2">
        <NavLink
          aria-label="AI Career Assistant home"
          className="flex items-center gap-3"
          onClick={onNavigate}
          to="/dashboard"
        >
          <span className="flex size-10 items-center justify-center rounded-xl bg-gradient-to-br from-violet-500 to-indigo-600 text-white shadow-lg shadow-violet-950/50">
            <Sparkles aria-hidden="true" size={20} />
          </span>
          <span>
            <span className="block text-sm font-semibold tracking-wide text-white">
              CareerPilot
            </span>
            <span className="mt-0.5 block text-[11px] text-slate-500">
              AI career workspace
            </span>
          </span>
        </NavLink>
        <button
          ref={closeButtonRef}
          aria-label="Close navigation menu"
          className="inline-flex min-h-10 min-w-10 items-center justify-center rounded-lg text-slate-400 hover:bg-white/5 md:hidden"
          onClick={onNavigate}
          type="button"
        >
          <X size={18} />
        </button>
      </div>

      <div className="mt-10 px-3 text-[10px] font-semibold uppercase tracking-[0.18em] text-slate-600">
        Workspace
      </div>
      <nav aria-label="Main navigation" className="mt-3 space-y-1">
        {navigation.map(({ label, path, icon: Icon }) => (
          <NavLink
            key={path}
            className={({ isActive }) =>
              `group flex min-h-11 items-center gap-3 rounded-xl px-3 text-[13px] font-medium transition ${
                isActive
                  ? "bg-violet-500/15 text-violet-200 ring-1 ring-violet-400/15"
                  : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-100"
              }`
            }
            onClick={onNavigate}
            to={path}
          >
            <Icon aria-hidden="true" size={17} strokeWidth={1.8} />
            {label}
          </NavLink>
        ))}
      </nav>

      <div className="mt-9 px-3 text-[10px] font-semibold uppercase tracking-[0.18em] text-slate-600">
        Account
      </div>
      <nav aria-label="Account navigation" className="mt-3">
        <NavLink
          className={({ isActive }) =>
            `flex min-h-11 items-center gap-3 rounded-xl px-3 text-[13px] font-medium transition ${
              isActive
                ? "bg-violet-500/15 text-violet-200 ring-1 ring-violet-400/15"
                : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-100"
            }`
          }
          onClick={onNavigate}
          to="/profile"
        >
          <UserRound aria-hidden="true" size={17} strokeWidth={1.8} />
          My Profile
        </NavLink>
      </nav>

      <div className="mt-auto rounded-2xl border border-violet-400/15 bg-gradient-to-br from-violet-500/10 to-indigo-500/[0.04] p-4">
        <div className="flex size-8 items-center justify-center rounded-lg bg-violet-400/15 text-violet-200">
          <Sparkles aria-hidden="true" size={16} />
        </div>
        <p className="mt-3 text-xs font-semibold text-slate-100">
          Keep your career workspace current
        </p>
        <p className="mt-1 text-[11px] leading-5 text-slate-500">
          Add a resume and saved jobs to get useful recommendations.
        </p>
        <Link
          className="mt-3 inline-flex min-h-8 items-center text-[10px] font-medium text-violet-300 hover:text-violet-200"
          onClick={onNavigate}
          to="/resume-analyzer"
        >
          Open resume analyzer
        </Link>
      </div>

      <div className="mt-4 flex items-center gap-3 rounded-xl px-2 py-2">
        <div
          aria-hidden="true"
          className="flex size-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-fuchsia-400 to-violet-600 text-xs font-bold text-white"
        >
          {initials || <UserRound size={15} />}
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs font-medium text-slate-200">
            {user?.full_name}
          </p>
          <p className="truncate text-[10px] text-slate-500">{user?.email}</p>
        </div>
        <button
          aria-label="Sign out"
          className="shrink-0 rounded-lg p-2 text-slate-500 transition hover:bg-white/[0.05] hover:text-slate-100"
          onClick={handleLogout}
          title="Sign out"
          type="button"
        >
          <LogOut aria-hidden="true" size={16} />
        </button>
      </div>
    </aside>
  );
}
