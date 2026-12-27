import {
  Activity,
  Bot,
  BriefcaseBusiness,
  BellRing,
  CalendarDays,
  ChartNoAxesCombined,
  FilePlus2,
  FileSearch,
  FileText,
  LoaderCircle,
  RefreshCw,
  Sparkles,
  Target,
  Trophy,
  UserRoundCheck,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import PageHeader from "../components/PageHeader.jsx";
import RecommendedJobsPreview from "../components/dashboard/RecommendedJobsPreview.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { getDashboardSummary } from "../services/dashboardService.js";
import { formatDateTimeInZone } from "../utils/dateTime.js";

const stats = [
  ["Resumes uploaded", "resume_count", FileText, "violet"],
  ["Saved jobs", "job_count", BriefcaseBusiness, "blue"],
  ["Applications", "application_count", Activity, "amber"],
  ["Interview-stage applications", "interview_count", UserRoundCheck, "emerald"],
  ["Offers", "offer_count", Trophy, "violet"],
];

const tones = {
  violet: "bg-violet-400/10 text-violet-300",
  blue: "bg-blue-400/10 text-blue-300",
  amber: "bg-amber-400/10 text-amber-300",
  emerald: "bg-emerald-400/10 text-emerald-300",
};

const statuses = [
  "Saved",
  "Applied",
  "Screening",
  "Assessment",
  "Interview",
  "Technical Interview",
  "HR Interview",
  "Rejected",
  "Offered",
  "Withdrawn",
  "Not Interested",
];
const statusTones = {
  Saved: "bg-slate-400",
  Applied: "bg-blue-400",
  Screening: "bg-cyan-400",
  Assessment: "bg-indigo-400",
  Interview: "bg-amber-400",
  "Technical Interview": "bg-orange-400",
  "HR Interview": "bg-yellow-400",
  Rejected: "bg-rose-400",
  Offered: "bg-emerald-400",
  Withdrawn: "bg-slate-500",
  "Not Interested": "bg-slate-500",
};

const quickActions = [
  ["Upload Resume", "/resume-analyzer", FilePlus2],
  ["Analyze Resume", "/resume-analyzer", FileSearch],
  ["Find Jobs", "/job-search", BriefcaseBusiness],
  ["View Recommendations", "/job-recommendations", Target],
  ["AI Career Agent", "/ai-agent", Bot],
  ["Track Applications", "/applications", Activity],
  ["Generate Cover Letter", "/cover-letters", Sparkles],
  ["Manage Interviews", "/interviews", CalendarDays],
  ["Manage Reminders", "/reminders", BellRing],
  ["View Analytics", "/analytics", ChartNoAxesCombined],
];

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function activityHref(activity) {
  if (activity.activity_type === "resume_uploaded") {
    return "/resume-analyzer";
  }
  return activity.application_id
    ? `/applications?application_id=${activity.application_id}`
    : "/applications";
}

function LoadingDashboard() {
  return (
    <div aria-label="Loading dashboard" className="space-y-5" role="status">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {stats.map(([label]) => (
          <div
            className="h-28 animate-pulse rounded-2xl border border-white/[0.07] bg-[#11111a]"
            key={label}
          />
        ))}
      </div>
      <div className="grid gap-5 xl:grid-cols-2">
        <div className="h-72 animate-pulse rounded-2xl border border-white/[0.07] bg-[#11111a]" />
        <div className="h-72 animate-pulse rounded-2xl border border-white/[0.07] bg-[#11111a]" />
      </div>
      <span className="sr-only">Loading your career data…</span>
    </div>
  );
}

function DashboardData({ data }) {
  const totalApplications = data.application_count;
  const dashboardResume = data.primary_resume || data.latest_resume;

  return (
    <>
      <section
        aria-label="Career statistics"
        className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5"
      >
        {stats.map(([label, key, Icon, tone]) => (
          <article
            className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:p-5"
            key={key}
          >
            <div className="flex items-start justify-between gap-2">
              <p className="text-xs font-medium text-slate-400">{label}</p>
              <span className={`flex size-9 shrink-0 items-center justify-center rounded-xl ${tones[tone]}`}>
                <Icon aria-hidden="true" size={17} />
              </span>
            </div>
            <p className="mt-5 text-2xl font-semibold tracking-tight text-white">
              {data[key].toLocaleString()}
            </p>
          </article>
        ))}
      </section>

      <section className="mt-5 grid gap-5 xl:grid-cols-2">
        <article className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a]">
          <div className="border-b border-white/[0.06] px-5 py-4">
            <h2 className="text-sm font-semibold text-slate-100">Recent activity</h2>
            <p className="mt-1 text-[11px] text-slate-500">
              Updates recorded from your resumes and application activity
            </p>
          </div>
          {data.recent_activities.length ? (
            <ul className="divide-y divide-white/[0.05]">
              {data.recent_activities.map((activity, index) => (
                <li
                  className="flex min-w-0 items-start gap-3 px-5 py-3.5"
                  key={
                    activity.activity_id ||
                    `${activity.activity_type}-${activity.related_id}-${index}`
                  }
                >
                  <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-violet-400/10 text-violet-300">
                    <Activity aria-hidden="true" size={15} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="break-words text-xs font-medium text-slate-200">
                      {activity.title}
                    </p>
                    <p className="mt-1 break-words text-[11px] text-slate-400">
                      {activity.description}
                    </p>
                    <time
                      className="mt-1 block text-[10px] text-slate-600"
                      dateTime={activity.occurred_at}
                    >
                      {formatDate(activity.occurred_at)}
                    </time>
                  </div>
                  <Link
                    className="shrink-0 text-[10px] text-violet-300 hover:text-violet-200"
                    to={activityHref(activity)}
                  >
                    View
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-5 py-8 text-center text-xs text-slate-500">
              No recent activity yet. Upload a resume or save a job to get started.
            </p>
          )}
        </article>

        <article className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a] p-5">
          <h2 className="text-sm font-semibold text-slate-100">
            Application status overview
          </h2>
          <p className="mt-1 text-[11px] text-slate-500">
            Distribution across your tracked applications
          </p>
          {totalApplications ? (
            <ul className="mt-5 space-y-4">
              {statuses.map((status) => {
                const count = data.application_status_summary[status] || 0;
                const percentage = Math.round((count / totalApplications) * 100);
                return (
                  <li key={status}>
                    <div className="mb-1.5 flex items-center justify-between gap-3 text-[11px]">
                      <span className="text-slate-300">{status}</span>
                      <span className="tabular-nums text-slate-500">
                        {count.toLocaleString()} · {percentage}%
                      </span>
                    </div>
                    <div
                      aria-label={`${status}: ${count} applications`}
                      aria-valuemax={totalApplications}
                      aria-valuemin="0"
                      aria-valuenow={count}
                      className="h-2 overflow-hidden rounded-full bg-white/[0.06]"
                      role="progressbar"
                    >
                      <div
                        className={`h-full rounded-full ${statusTones[status]}`}
                        style={{ width: `${percentage}%` }}
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="mt-7 text-center text-xs text-slate-500">
              Your application status breakdown will appear after you save a job.
            </p>
          )}
          <Link
            className="mt-5 inline-flex min-h-9 items-center text-[11px] font-medium text-violet-300 hover:text-violet-200"
            to="/applications"
          >
            Open application tracker
          </Link>
        </article>
      </section>

      <section
        aria-label="Upcoming interviews and overdue reminders"
        className="mt-5 grid gap-5 xl:grid-cols-2"
      >
        <article className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a]">
          <div className="flex items-start justify-between gap-3 border-b border-white/[0.06] px-5 py-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Upcoming interviews
              </h2>
              <p className="mt-1 text-[11px] text-slate-500">
                Your next scheduled interviews
              </p>
            </div>
            <Link
              className="min-h-8 shrink-0 text-[11px] text-violet-300 hover:text-violet-200"
              to="/interviews"
            >
              View all
            </Link>
          </div>
          {data.upcoming_interviews.length ? (
            <ul className="divide-y divide-white/[0.05]">
              {data.upcoming_interviews.map((interview) => (
                <li className="flex min-w-0 items-start gap-3 px-5 py-3.5" key={interview.id}>
                  <CalendarDays
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-amber-300"
                    size={16}
                  />
                  <div className="min-w-0 flex-1">
                    <p className="break-words text-xs font-medium text-slate-200">
                      {interview.title}
                    </p>
                    <p className="mt-1 break-words text-[11px] text-slate-400">
                      {interview.job_title} at {interview.company}
                    </p>
                    <time
                      className="mt-1 block text-[10px] text-slate-500"
                      dateTime={interview.scheduled_start}
                    >
                      {formatDateTimeInZone(
                        interview.scheduled_start,
                        interview.timezone,
                      )}{" "}
                      · {interview.timezone}
                    </time>
                    <Link
                      className="mt-2 inline-flex min-h-7 items-center text-[10px] text-violet-300 hover:text-violet-200"
                      to="/interviews"
                    >
                      Manage interviews
                    </Link>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-5 py-8 text-center text-xs text-slate-500">
              No upcoming interviews. Schedule one from your application tracker.
            </p>
          )}
        </article>

        <article className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a]">
          <div className="flex items-start justify-between gap-3 border-b border-white/[0.06] px-5 py-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Overdue reminders
              </h2>
              <p className="mt-1 text-[11px] text-slate-500">
                Pending reminders past their scheduled time
              </p>
            </div>
            <Link
              className="min-h-8 shrink-0 text-[11px] text-violet-300 hover:text-violet-200"
              to="/reminders?state=overdue"
            >
              View all
            </Link>
          </div>
          {data.overdue_reminders.length ? (
            <ul className="divide-y divide-white/[0.05]">
              {data.overdue_reminders.map((reminder) => (
                <li className="flex min-w-0 items-start gap-3 px-5 py-3.5" key={reminder.id}>
                  <BellRing
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-rose-300"
                    size={16}
                  />
                  <div className="min-w-0 flex-1">
                    <p className="break-words text-xs font-medium text-slate-200">
                      {reminder.title}
                    </p>
                    {reminder.company && (
                      <p className="mt-1 break-words text-[11px] text-slate-400">
                        {reminder.job_title} at {reminder.company}
                      </p>
                    )}
                    <time
                      className="mt-1 block text-[10px] text-slate-500"
                      dateTime={reminder.snoozed_until || reminder.remind_at}
                    >
                      Due{" "}
                      {formatDateTimeInZone(
                        reminder.snoozed_until || reminder.remind_at,
                        reminder.timezone,
                      )}
                    </time>
                    <Link
                      className="mt-2 inline-flex min-h-7 items-center text-[10px] text-violet-300 hover:text-violet-200"
                      to={`/reminders?reminder_id=${reminder.id}`}
                    >
                      Review reminder
                    </Link>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-5 py-8 text-center text-xs text-slate-500">
              No overdue reminders. Your follow-ups are up to date.
            </p>
          )}
        </article>
      </section>

      <section className="mt-5 grid gap-5 xl:grid-cols-2">
        <article className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a] p-5">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Primary resume</h2>
              <p className="mt-1 text-[11px] text-slate-500">
                Used as the default for personalized career tools
              </p>
            </div>
            <FileText aria-hidden="true" className="shrink-0 text-violet-300" size={18} />
          </div>
          {dashboardResume ? (
            <div className="mt-5 min-w-0 rounded-xl border border-white/[0.06] bg-white/[0.02] p-4">
              <p className="break-all text-xs font-medium text-slate-200">
                {dashboardResume.file_name}
              </p>
              <time
                className="mt-1 block text-[10px] text-slate-500"
                dateTime={dashboardResume.uploaded_at}
              >
                Version {dashboardResume.version_number} · Uploaded{" "}
                {formatDate(dashboardResume.uploaded_at)}
              </time>
              {dashboardResume.latest_analysis ? (
                <p className="mt-3 text-[11px] leading-5 text-slate-300">
                  Saved analysis · Overall{" "}
                  {dashboardResume.latest_analysis.overall_score}/100 · ATS{" "}
                  {dashboardResume.latest_analysis.ats_compatibility}/100 ·{" "}
                  {formatDate(dashboardResume.latest_analysis.created_at)}
                </p>
              ) : (
                <p className="mt-3 text-[11px] leading-5 text-slate-400">
                  No saved analysis for this resume yet. Analysis runs only when
                  you request it.
                </p>
              )}
              {data.latest_resume &&
                data.latest_resume.id !== dashboardResume.id && (
                  <p className="mt-2 break-all text-[10px] text-slate-500">
                    Latest upload: {data.latest_resume.file_name} ·{" "}
                    {formatDate(data.latest_resume.uploaded_at)}
                  </p>
                )}
              <Link
                className="mt-3 inline-flex min-h-9 items-center gap-1 text-[11px] font-medium text-violet-300 hover:text-violet-200"
                to="/resume-analyzer"
              >
                Open resume analyzer
              </Link>
            </div>
          ) : (
            <div className="mt-5 rounded-xl border border-dashed border-white/[0.1] px-4 py-7 text-center">
              <p className="text-xs text-slate-400">No resume uploaded yet.</p>
              <Link
                className="mt-3 inline-flex min-h-9 items-center text-[11px] font-medium text-violet-300 hover:text-violet-200"
                to="/resume-analyzer"
              >
                Upload your first resume
              </Link>
            </div>
          )}
        </article>
        <RecommendedJobsPreview />
      </section>

      <section className="mt-5 rounded-2xl border border-white/[0.07] bg-[#11111a] p-5">
        <h2 className="text-sm font-semibold text-slate-100">Quick actions</h2>
        <p className="mt-1 text-[11px] text-slate-500">
          Jump to a career workspace task
        </p>
        <nav
          aria-label="Dashboard quick actions"
          className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4"
        >
          {quickActions.map(([label, to, Icon]) => (
            <Link
              className="flex min-h-11 min-w-0 items-center gap-2.5 rounded-xl border border-white/[0.07] bg-white/[0.02] px-3 py-2.5 text-xs text-slate-300 transition hover:border-violet-400/20 hover:bg-violet-400/[0.04] hover:text-white"
              key={label}
              to={to}
            >
              <Icon aria-hidden="true" className="shrink-0 text-violet-300" size={15} />
              <span className="min-w-0 break-words">{label}</span>
            </Link>
          ))}
        </nav>
      </section>
    </>
  );
}

export default function DashboardPage() {
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadSummary = useCallback(async (signal) => {
    setLoading(true);
    setError("");
    try {
      setData(await getDashboardSummary({ signal }));
    } catch (requestError) {
      if (requestError?.code !== "ERR_CANCELED") {
        const status = requestError?.response?.status;
        setError(
          status === 401
            ? "Your session expired. Sign in again to continue."
            : status >= 500
              ? "The backend service could not load your dashboard right now. Please retry shortly."
              : "Your dashboard could not be loaded. Check your connection and retry.",
        );
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadSummary(controller.signal);
    return () => controller.abort();
  }, [loadSummary]);

  return (
    <>
      <PageHeader
        eyebrow="Your career workspace"
        title={`Welcome, ${user.full_name}`}
        description="A current overview of your resumes, saved jobs, and applications."
      />
      {loading ? (
        <LoadingDashboard />
      ) : error ? (
        <section
          aria-label="Dashboard error"
          className="rounded-2xl border border-rose-400/15 bg-rose-400/[0.04] p-6 text-center"
          role="alert"
        >
          <p className="text-sm text-rose-200">{error}</p>
          <button
            className="mt-4 inline-flex min-h-10 items-center gap-2 rounded-lg border border-white/[0.1] px-4 text-xs text-slate-200 hover:bg-white/[0.05]"
            onClick={() => void loadSummary()}
            type="button"
          >
            <RefreshCw aria-hidden="true" size={14} />
            Retry
          </button>
        </section>
      ) : data ? (
        <DashboardData data={data} />
      ) : (
        <div className="flex items-center justify-center py-12 text-xs text-slate-500">
          <LoaderCircle aria-hidden="true" className="mr-2 animate-spin" size={15} />
          Loading dashboard…
        </div>
      )}
    </>
  );
}
