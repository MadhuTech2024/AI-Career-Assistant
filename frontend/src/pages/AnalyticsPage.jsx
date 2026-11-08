import {
  AlertCircle,
  BarChart3,
  CalendarDays,
  RefreshCw,
  Target,
  TrendingUp,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import PageHeader from "../components/PageHeader.jsx";
import { getAnalyticsSummary } from "../services/analyticsService.js";

const PERIODS = [
  ["30d", "Last 30 days"],
  ["90d", "Last 90 days"],
  ["6m", "Last 6 months"],
  ["12m", "Last 12 months"],
];
const LOCAL_TIMEZONE =
  Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const SERIES = [
  ["applications_created", "Created", "bg-violet-400"],
  ["applications_submitted", "Submitted", "bg-sky-400"],
  ["interviews_scheduled", "Interviews", "bg-amber-300"],
  ["offers_received", "Offers", "bg-emerald-400"],
];

function getErrorMessage(error) {
  const status = error?.response?.status;
  const detail = error?.response?.data?.detail;
  const message =
    (typeof detail === "string" ? detail : detail?.message) ||
    error?.response?.data?.error?.message;
  if (status === 401) return "Your session expired. Sign in again to continue.";
  if (status === 422) return message || "The selected reporting period is invalid.";
  if (status >= 500) return "Analytics could not be loaded right now.";
  if (error?.response) return message || "Analytics could not be loaded.";
  return "Could not reach the server. Check your connection.";
}

function formatMonth(month) {
  const [year, value] = month.split("-").map(Number);
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    year: "2-digit",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(year, value - 1, 1)));
}

function MetricCard({ label, value, detail, icon: Icon }) {
  return (
    <article className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs text-slate-400">{label}</p>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-white">
            {value.toLocaleString()}
          </p>
        </div>
        <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-violet-400/10 text-violet-200">
          <Icon aria-hidden="true" size={17} />
        </span>
      </div>
      {detail && <p className="mt-2 text-[11px] leading-5 text-slate-500">{detail}</p>}
    </article>
  );
}

function ConversionCard({ label, conversion }) {
  return (
    <div className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-3">
      <p className="text-xs text-slate-400">{label}</p>
      <p className="mt-1 text-lg font-semibold tabular-nums text-slate-100">
        {conversion.rate_percent.toFixed(1)}%
      </p>
      <p className="text-[10px] text-slate-500">
        {conversion.numerator.toLocaleString()} of{" "}
        {conversion.denominator.toLocaleString()}
      </p>
    </div>
  );
}

function MonthlyChart({ rows }) {
  const maximum = Math.max(
    1,
    ...rows.flatMap((row) => SERIES.map(([key]) => row[key] || 0)),
  );
  const hasData = rows.some((row) =>
    SERIES.some(([key]) => row[key] > 0),
  );

  if (!rows.length || !hasData) {
    return (
      <p className="rounded-xl border border-dashed border-white/10 px-4 py-8 text-center text-xs text-slate-500">
        No monthly activity in this reporting period.
      </p>
    );
  }

  return (
    <>
      <div aria-hidden="true" className="overflow-x-auto pb-2">
        <div className="flex min-w-[560px] items-end gap-3 border-b border-white/[0.07] px-2">
          {rows.map((row) => (
            <div
              className="flex min-w-0 flex-1 flex-col items-center"
              key={row.month}
            >
              <div className="flex h-44 w-full items-end justify-center gap-1">
                {SERIES.map(([key, label, color]) => (
                  <div
                    className={`w-3 max-w-[18%] rounded-t-sm ${color}`}
                    key={key}
                    style={{
                      height: `${Math.max(3, ((row[key] || 0) / maximum) * 100)}%`,
                    }}
                    title={`${label}: ${row[key] || 0}`}
                  />
                ))}
              </div>
              <span className="py-2 text-[10px] text-slate-500">
                {formatMonth(row.month)}
              </span>
            </div>
          ))}
        </div>
      </div>
      <table className="sr-only">
        <caption>
          Monthly applications, submissions, interviews, and offers
        </caption>
        <thead>
          <tr>
            <th scope="col">Month</th>
            {SERIES.map(([, label]) => (
              <th key={label} scope="col">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.month}>
              <th scope="row">{formatMonth(row.month)}</th>
              {SERIES.map(([key, label]) => (
                <td key={label}>{row[key] || 0}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function StatusChart({ distribution }) {
  const entries = Object.entries(distribution).filter(([, count]) => count > 0);
  const maximum = Math.max(1, ...entries.map(([, count]) => count));
  if (!entries.length) {
    return (
      <p className="rounded-xl border border-dashed border-white/10 px-4 py-8 text-center text-xs text-slate-500">
        Application status data will appear when you track jobs.
      </p>
    );
  }

  return (
    <ul aria-label="Applications by status" className="space-y-3">
      {entries.map(([status, count]) => (
        <li className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1" key={status}>
          <span className="truncate text-xs capitalize text-slate-300">
            {status.replaceAll("_", " ")}
          </span>
          <span className="text-xs tabular-nums text-slate-400">
            {count.toLocaleString()}
          </span>
          <div
            aria-hidden="true"
            className="col-span-2 h-1.5 overflow-hidden rounded-full bg-white/[0.06]"
          >
            <div
              className="h-full rounded-full bg-gradient-to-r from-violet-500 to-indigo-400"
              style={{ width: `${(count / maximum) * 100}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

export default function AnalyticsPage() {
  const [period, setPeriod] = useState("90d");
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setSummary(
        await getAnalyticsSummary({
          period,
          timezone: LOCAL_TIMEZONE,
        }),
      );
    } catch (caught) {
      setSummary(null);
      setError(getErrorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    load();
  }, [load]);

  const conversions = useMemo(() => {
    if (!summary) return [];
    return [
      ["Saved → applied", summary.applications.conversions.saved_to_applied],
      ["Applied → interview", summary.applications.conversions.applied_to_interview],
      ["Interview → offer", summary.applications.conversions.interview_to_offer],
      ["Application → offer", summary.applications.conversions.application_to_offer],
      ["Rejection rate", summary.applications.conversions.rejection_rate],
    ];
  }, [summary]);

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        eyebrow="Measure your progress"
        title="Career analytics"
        description="A user-scoped view of application outcomes, interviews, and follow-ups for the selected period."
        action={
          <label className="w-full space-y-1.5 text-xs text-slate-400 sm:w-48">
            Reporting period
            <select
              className="field-control w-full"
              onChange={(event) => setPeriod(event.target.value)}
              value={period}
            >
              {PERIODS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        }
      />

      {error && (
        <div className="mb-5 rounded-2xl border border-rose-400/15 bg-rose-400/[0.04] p-5 text-center">
          <AlertCircle aria-hidden="true" className="mx-auto text-rose-300" size={22} />
          <p className="mt-3 text-sm text-slate-200">{error}</p>
          <button className="button-secondary mt-4" onClick={load} type="button">
            <RefreshCw aria-hidden="true" size={14} />
            Retry
          </button>
        </div>
      )}

      {loading ? (
        <div aria-label="Loading analytics" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" role="status">
          {[0, 1, 2, 3, 4, 5, 6, 7].map((item) => (
            <div
              className="h-28 animate-pulse rounded-2xl border border-white/[0.06] bg-white/[0.025]"
              key={item}
            />
          ))}
        </div>
      ) : summary && !error ? (
        <div className="space-y-5">
          <section aria-label="Career metrics" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <MetricCard
              detail={`${summary.applications.total_saved_jobs.toLocaleString()} saved`}
              icon={Target}
              label="Active applications"
              value={summary.applications.total_active_applications}
            />
            <MetricCard
              detail={`${summary.applications.applications_submitted_in_period.toLocaleString()} submitted in period`}
              icon={TrendingUp}
              label="Submitted applications"
              value={summary.applications.total_applied}
            />
            <MetricCard
              detail={`${summary.interviews.completed_interviews.toLocaleString()} completed`}
              icon={CalendarDays}
              label="Upcoming interviews"
              value={summary.interviews.upcoming_interviews}
            />
            <MetricCard
              detail={`${summary.reminders.pending_followups.toLocaleString()} pending`}
              icon={BarChart3}
              label="Overdue reminders"
              value={summary.reminders.overdue_reminders}
            />
          </section>

          <div className="grid gap-5 lg:grid-cols-[minmax(0,1.5fr)_minmax(260px,0.8fr)]">
            <section className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:p-5">
              <div className="mb-4">
                <h2 className="text-sm font-semibold text-slate-100">
                  Monthly activity
                </h2>
                <p className="mt-1 text-xs text-slate-500">
                  Counts by month in {summary.trends.timezone}.
                </p>
              </div>
              <MonthlyChart rows={summary.trends.monthly} />
              <div className="mt-4 flex flex-wrap gap-x-4 gap-y-2">
                {SERIES.map(([key, label, color]) => (
                  <span className="inline-flex items-center gap-1.5 text-[10px] text-slate-400" key={key}>
                    <span aria-hidden="true" className={`size-2 rounded-sm ${color}`} />
                    {label}
                  </span>
                ))}
              </div>
            </section>

            <section className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:p-5">
              <div className="mb-4">
                <h2 className="text-sm font-semibold text-slate-100">
                  Active applications by status
                </h2>
                <p className="mt-1 text-xs text-slate-500">
                  Archived applications are excluded.
                </p>
              </div>
              <StatusChart
                distribution={summary.applications.status_distribution}
              />
            </section>
          </div>

          <section className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:p-5">
            <div className="mb-4">
              <h2 className="text-sm font-semibold text-slate-100">
                Conversion rates
              </h2>
              <p className="mt-1 text-xs leading-5 text-slate-500">
                Rates use the server-defined cohorts for this account and reporting period; a zero denominator returns 0%.
              </p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              {conversions.map(([label, conversion]) => (
                <ConversionCard
                  conversion={conversion}
                  key={label}
                  label={label}
                />
              ))}
            </div>
          </section>

          <section className="grid gap-3 sm:grid-cols-3">
            <Link
              className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 text-sm text-violet-200 transition hover:border-violet-400/30"
              to="/applications"
            >
              View application pipeline
            </Link>
            <Link
              className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 text-sm text-violet-200 transition hover:border-violet-400/30"
              to="/interviews"
            >
              Manage interviews
            </Link>
            <Link
              className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 text-sm text-violet-200 transition hover:border-violet-400/30"
              to="/reminders"
            >
              Manage follow-ups
            </Link>
          </section>
        </div>
      ) : null}
    </div>
  );
}
