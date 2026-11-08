import { BriefcaseBusiness, CalendarDays, FileText, UserRound } from "lucide-react";
import { Link } from "react-router-dom";
import PageHeader from "../components/PageHeader.jsx";
import { useAuth } from "../context/AuthContext.jsx";

export default function ProfilePage() {
  const { user } = useAuth();
  const initials = user.full_name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();

  return (
    <>
      <PageHeader
        eyebrow="Your career identity"
        title="My Profile"
        description="Review your account information and continue building your career profile."
      />

      <section className="grid gap-5 xl:grid-cols-[0.8fr_1.2fr]">
        <article className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-5 sm:p-6">
          <div className="flex items-center gap-2">
            <UserRound aria-hidden="true" className="text-violet-300" size={16} />
            <h2 className="text-sm font-semibold text-slate-100">
              Account information
            </h2>
          </div>
          <div className="mt-5 flex items-center gap-4 border-b border-white/[0.06] pb-5">
            <div
              aria-hidden="true"
              className="flex size-14 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-fuchsia-400 to-violet-600 text-lg font-bold text-white"
            >
              {initials}
            </div>
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-slate-100">
                {user.full_name}
              </p>
              <p className="mt-1 truncate text-[11px] text-slate-500">
                {user.email}
              </p>
            </div>
          </div>
          <div className="mt-5 flex items-start gap-3">
            <CalendarDays
              aria-hidden="true"
              className="mt-0.5 text-slate-500"
              size={15}
            />
            <div>
              <p className="text-[10px] text-slate-500">Account created</p>
              <p className="mt-1 text-xs text-slate-200">
                {new Date(user.created_at).toLocaleDateString()}
              </p>
            </div>
          </div>
        </article>

        <article className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-5 sm:p-6">
          <div className="flex items-center gap-2">
            <BriefcaseBusiness
              aria-hidden="true"
              className="text-violet-300"
              size={16}
            />
            <h2 className="text-sm font-semibold text-slate-100">
              Career profile
            </h2>
          </div>
          <p className="mt-3 text-xs leading-6 text-slate-400">
            Your account profile currently includes your name and email address.
            Resume and job information is managed separately and is not shown as
            profile data here.
          </p>
          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            <Link
              className="flex min-h-20 items-center gap-3 rounded-xl border border-white/[0.07] bg-white/[0.02] p-4 transition hover:border-violet-400/20 hover:bg-violet-400/[0.03]"
              to="/resume-analyzer"
            >
              <FileText
                aria-hidden="true"
                className="shrink-0 text-violet-300"
                size={17}
              />
              <span>
                <span className="block text-xs font-medium text-slate-200">
                  Resume Analyzer
                </span>
                <span className="mt-1 block text-[10px] text-slate-500">
                  Review your resume
                </span>
              </span>
            </Link>
            <Link
              className="flex min-h-20 items-center gap-3 rounded-xl border border-white/[0.07] bg-white/[0.02] p-4 transition hover:border-violet-400/20 hover:bg-violet-400/[0.03]"
              to="/job-search"
            >
              <BriefcaseBusiness
                aria-hidden="true"
                className="shrink-0 text-violet-300"
                size={17}
              />
              <span>
                <span className="block text-xs font-medium text-slate-200">
                  Job Search
                </span>
                <span className="mt-1 block text-[10px] text-slate-500">
                  Explore saved roles
                </span>
              </span>
            </Link>
          </div>
        </article>
      </section>
    </>
  );
}
