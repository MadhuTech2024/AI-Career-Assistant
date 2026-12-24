import {
  Activity,
  AlertCircle,
  BriefcaseBusiness,
  CalendarDays,
  ChevronDown,
  LoaderCircle,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import PageHeader from "../components/PageHeader.jsx";
import { getApplicationActivity } from "../services/activityService.js";
import { listInterviews } from "../services/interviewService.js";
import {
  APPLICATION_STATUSES,
  deleteApplication,
  getApplications,
  updateJobStatus,
} from "../services/jobService.js";
import { formatDateTimeInZone } from "../utils/dateTime.js";

function friendlyError(error) {
  const status = error?.response?.status;
  if (status === 401) return "Your session expired. Sign in again to continue.";
  if (status === 403) return "You don’t have permission to view these applications.";
  if (status === 404) return "This application could not be found. Refresh and retry.";
  if (status >= 500) return "The server could not load the application tracker.";
  if (error?.response) return "The application tracker request could not be completed.";
  return "Could not reach the server. Check your connection and try again.";
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Date unavailable" : date.toLocaleDateString();
}

const summaryStatuses = [
  ["Total applications", null, "text-violet-300"],
  ["Saved", "Saved", "text-slate-300"],
  ["Applied", "Applied", "text-blue-300"],
  ["Interviews", "interviews", "text-amber-300"],
  ["Offers", "Offered", "text-emerald-300"],
];
const activityTypes = [
  ["status_changed", "Status changed"],
  ["application_created", "Application saved"],
  ["interview_scheduled", "Interview scheduled"],
  ["interview_rescheduled", "Interview rescheduled"],
  ["interview_completed", "Interview completed"],
  ["interview_cancelled", "Interview cancelled"],
  ["reminder_created", "Reminder created"],
  ["reminder_completed", "Reminder completed"],
  ["reminder_rescheduled", "Reminder rescheduled"],
  ["reminder_cancelled", "Reminder cancelled"],
  ["reminder_updated", "Reminder updated"],
  ["note_added", "Note updated"],
  ["offer_received", "Offer received"],
  ["application_rejected", "Application rejected"],
  ["application_withdrawn", "Application withdrawn"],
  ["application_archived", "Application archived"],
  ["application_restored", "Application restored"],
];

export default function ApplicationsPage() {
  const [searchParams] = useSearchParams();
  const requestedApplicationId =
    Number(searchParams.get("application_id")) || null;
  const [applications, setApplications] = useState([]);
  const [interviewsByApplication, setInterviewsByApplication] = useState({});
  const [expandedTimelineId, setExpandedTimelineId] = useState(null);
  const [activityByApplication, setActivityByApplication] = useState({});
  const [activityLoadingId, setActivityLoadingId] = useState(null);
  const [activityErrors, setActivityErrors] = useState({});
  const [activityFilter, setActivityFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [activeStatus, setActiveStatus] = useState("All");
  const [query, setQuery] = useState("");
  const [updatingId, setUpdatingId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);
  const [actionError, setActionError] = useState("");
  const [actionNotice, setActionNotice] = useState("");

  const refreshApplications = useCallback(async (signal) => {
    setLoading(true);
    setLoadError("");
    try {
      const [response, interviewResponse] = await Promise.all([
        getApplications({ signal }),
        listInterviews({ limit: 100, sort: "asc", signal }),
      ]);
      setApplications(response.applications);
      setInterviewsByApplication(
        interviewResponse.interviews.reduce((grouped, interview) => {
          grouped[interview.application_id] = [
            ...(grouped[interview.application_id] || []),
            interview,
          ];
          return grouped;
        }, {}),
      );
    } catch (error) {
      if (error?.code !== "ERR_CANCELED") {
        setLoadError(friendlyError(error));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  const loadActivity = useCallback(
    async (
      applicationId,
      { eventType, offset = 0, append = false } = {},
    ) => {
      setActivityLoadingId(applicationId);
      setActivityErrors((current) => ({ ...current, [applicationId]: "" }));
      try {
        const response = await getApplicationActivity(applicationId, {
          event_type: eventType,
          limit: 20,
          offset,
        });
        setActivityByApplication((current) => {
          const previous = current[applicationId];
          return {
            ...current,
            [applicationId]: {
              ...response,
              activities: append
                ? [...(previous?.activities || []), ...response.activities]
                : response.activities,
            },
          };
        });
      } catch (error) {
        setActivityErrors((current) => ({
          ...current,
          [applicationId]: friendlyError(error),
        }));
      } finally {
        setActivityLoadingId(null);
      }
    },
    [],
  );

  useEffect(() => {
    const controller = new AbortController();
    void refreshApplications(controller.signal);
    return () => controller.abort();
  }, [refreshApplications]);

  useEffect(() => {
    if (
      !requestedApplicationId ||
      !applications.some((application) => application.id === requestedApplicationId)
    ) {
      return;
    }
    setExpandedTimelineId(requestedApplicationId);
    if (!activityByApplication[requestedApplicationId]) {
      setActivityFilter("all");
      void loadActivity(requestedApplicationId);
    }
  }, [
    activityByApplication,
    applications,
    loadActivity,
    requestedApplicationId,
  ]);

  const filtered = useMemo(() => {
    const normalizedQuery = query.trim().toLocaleLowerCase();
    return applications.filter((application) => {
      const matchesStatus =
        activeStatus === "All" || application.status === activeStatus;
      const matchesSearch = `${application.job?.company || ""} ${
        application.job?.title || ""
      } ${application.job?.location || ""}`
        .toLocaleLowerCase()
        .includes(normalizedQuery);
      return matchesStatus && matchesSearch;
    });
  }, [activeStatus, applications, query]);

  async function changeStatus(application, status) {
    if (updatingId !== null || application.status === status) return;
    setUpdatingId(application.id);
    setActionError("");
    setActionNotice("");
    try {
      const updated = await updateJobStatus(application.job_id, status);
      setApplications((current) =>
        current.map((item) =>
          item.id === application.id
            ? {
                ...item,
                status: updated.application_status,
              }
            : item,
        ),
      );
    } catch (error) {
      setActionError(friendlyError(error));
    } finally {
      setUpdatingId(null);
    }
  }

  async function removeTracker(application) {
    if (deletingId !== null) return;
    const jobName = `${application.job?.title || "this job"} at ${
      application.job?.company || "this company"
    }`;
    if (
      !window.confirm(
        `Remove the application tracker for ${jobName}? This also deletes its tracker history, reminders, and interviews. The saved job listing will remain available in Job Search.`,
      )
    ) {
      return;
    }

    setDeletingId(application.id);
    setActionError("");
    setActionNotice("");
    try {
      await deleteApplication(application.id);
      setApplications((current) =>
        current.filter((item) => item.id !== application.id),
      );
      setInterviewsByApplication((current) => {
        const updated = { ...current };
        delete updated[application.id];
        return updated;
      });
      setActivityByApplication((current) => {
        const updated = { ...current };
        delete updated[application.id];
        return updated;
      });
      setExpandedTimelineId((current) =>
        current === application.id ? null : current,
      );
      setActionNotice("Application tracking entry removed. The saved job remains available in Job Search.");
    } catch (error) {
      setActionError(friendlyError(error));
    } finally {
      setDeletingId(null);
    }
  }

  function countFor(status) {
    if (status === "interviews") {
      return applications.filter((application) =>
        ["Interview", "Technical Interview", "HR Interview"].includes(
          application.status,
        ),
      ).length;
    }
    return status
      ? applications.filter((application) => application.status === status).length
      : applications.length;
  }

  async function toggleTimeline(applicationId) {
    if (expandedTimelineId === applicationId) {
      setExpandedTimelineId(null);
      return;
    }
    setExpandedTimelineId(applicationId);
    setActivityFilter("all");
    if (!activityByApplication[applicationId]) {
      await loadActivity(applicationId);
    }
  }

  function changeActivityFilter(applicationId, eventType) {
    setActivityFilter(eventType);
    void loadActivity(applicationId, {
      eventType: eventType === "all" ? undefined : eventType,
    });
  }

  return (
    <>
      <PageHeader
        eyebrow="Stay organized"
        title="Application Tracker"
        description="Track the saved jobs you created and update each application's status."
        action={
          <Link
            className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-violet-500 px-4 text-xs font-semibold text-white hover:bg-violet-400"
            to="/job-search"
          >
            <BriefcaseBusiness size={15} />
            Find jobs
          </Link>
        }
      />

      <section
        aria-label="Application statistics"
        className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5"
      >
        {summaryStatuses.map(([label, status, tone]) => (
          <article
            className="min-w-0 rounded-xl border border-white/[0.07] bg-[#11111a] px-4 py-3.5"
            key={label}
          >
            <p className="text-[10px] text-slate-500">{label}</p>
            <p className={`mt-2 text-xl font-semibold ${tone}`}>
              {loading ? "—" : countFor(status)}
            </p>
          </article>
        ))}
      </section>

      <section className="overflow-hidden rounded-2xl border border-white/[0.07] bg-[#11111a]">
        <div className="flex flex-col justify-between gap-4 border-b border-white/[0.06] p-4 sm:flex-row sm:items-center sm:px-5">
          <div
            aria-label="Filter applications by status"
            className="flex flex-wrap gap-1"
          >
            {["All", ...APPLICATION_STATUSES].map((status) => (
              <button
                aria-pressed={activeStatus === status}
                className={`rounded-lg px-3 py-1.5 text-[10px] font-medium transition ${
                  activeStatus === status
                    ? "bg-violet-400/15 text-violet-200"
                    : "text-slate-500 hover:bg-white/[0.04] hover:text-slate-300"
                }`}
                key={status}
                onClick={() => setActiveStatus(status)}
                type="button"
              >
                {status}
              </button>
            ))}
          </div>
          <label className="flex min-h-9 min-w-0 items-center gap-2 rounded-lg border border-white/[0.07] px-2.5 sm:w-56">
            <Search aria-hidden="true" className="shrink-0 text-slate-600" size={13} />
            <span className="sr-only">Search applications</span>
            <input
              className="min-w-0 flex-1 bg-transparent text-[10px] text-slate-200 outline-none placeholder:text-slate-600"
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search company, role..."
              value={query}
            />
          </label>
        </div>

        {loadError && (
          <div
            className="flex flex-wrap items-center justify-between gap-3 border-b border-rose-400/10 bg-rose-400/[0.04] px-4 py-3 sm:px-5"
            role="alert"
          >
            <p className="flex items-center gap-2 text-xs text-rose-200">
              <AlertCircle size={14} />
              {loadError}
            </p>
            <button
              className="rounded-lg border border-rose-300/20 px-3 py-1.5 text-[11px] text-rose-100 hover:bg-rose-300/10"
              onClick={() => void refreshApplications()}
              type="button"
            >
              Retry
            </button>
          </div>
        )}
        {actionError && (
          <p className="border-b border-rose-400/10 px-4 py-3 text-xs text-rose-200 sm:px-5" role="alert">
            {actionError}
          </p>
        )}
        {actionNotice && (
          <p className="border-b border-emerald-400/10 px-4 py-3 text-xs text-emerald-200 sm:px-5" role="status">
            {actionNotice}
          </p>
        )}

        <div className="hidden grid-cols-[1.1fr_1.7fr_0.8fr_1.4fr] gap-4 border-b border-white/[0.05] px-5 py-3 text-[9px] font-semibold uppercase tracking-wider text-slate-600 lg:grid">
          <span>Company</span>
          <span>Role</span>
          <span>Added</span>
          <span>Status</span>
        </div>

        {loading && applications.length === 0 ? (
          <div className="flex items-center justify-center gap-2 px-5 py-12 text-xs text-slate-500" role="status">
            <LoaderCircle className="animate-spin" size={15} />
            Loading your applications…
          </div>
        ) : filtered.length ? (
          <div className="divide-y divide-white/[0.05]">
            {filtered.map((application) => (
              <article
                className="grid min-w-0 gap-3 px-4 py-4 transition hover:bg-white/[0.015] sm:px-5 lg:grid-cols-[1.1fr_1.7fr_0.8fr_1.4fr] lg:items-center lg:gap-4"
                key={application.id}
              >
                <div className="flex min-w-0 items-center gap-2.5">
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-violet-400/15 text-violet-300">
                    <BriefcaseBusiness size={14} />
                  </span>
                  <span className="break-words text-xs font-medium text-slate-200">
                    {application.job?.company || "Company unavailable"}
                  </span>
                </div>
                <div className="min-w-0">
                  <p className="break-words text-xs text-slate-300">
                    {application.job?.title || "Role unavailable"}
                  </p>
                  {application.job?.location && (
                    <p className="mt-1 break-words text-[9px] text-slate-600">
                      {application.job.location}
                    </p>
                  )}
                  {interviewsByApplication[application.id]?.length > 0 && (
                    <p className="mt-1 break-words text-[9px] text-slate-500">
                      {interviewsByApplication[application.id].length} interview
                      {interviewsByApplication[application.id].length === 1
                        ? ""
                        : "s"}
                      {" · "}
                      {interviewsByApplication[application.id][0].title}
                      {" · "}
                      {formatDateTimeInZone(
                        interviewsByApplication[application.id][0]
                          .scheduled_start,
                        interviewsByApplication[application.id][0].timezone,
                      )}
                    </p>
                  )}
                  <Link
                    className="mt-1 inline-flex min-h-7 items-center text-[10px] text-violet-300 hover:text-violet-200"
                    to={`/interviews?application_id=${application.id}`}
                  >
                    Schedule interview
                  </Link>
                </div>
                <div className="inline-flex items-center gap-1.5 text-[10px] text-slate-500 lg:text-xs">
                  <CalendarDays aria-hidden="true" size={12} />
                  {formatDate(application.created_at)}
                </div>
                <div className="flex flex-wrap items-center gap-2 text-[10px] text-slate-500">
                  <span className="lg:sr-only">Application status</span>
                  <select
                    aria-label={`Status for ${application.job?.title || "application"}`}
                    className="min-h-9 max-w-full rounded-lg border border-white/[0.08] bg-[#171722] px-2.5 text-[11px] text-slate-200 outline-none focus:border-violet-400/50 disabled:opacity-50"
                    disabled={updatingId !== null || deletingId !== null}
                    onChange={(event) =>
                      void changeStatus(application, event.target.value)
                    }
                    value={application.status}
                  >
                    {APPLICATION_STATUSES.map((status) => (
                      <option key={status} value={status}>
                        {status}
                      </option>
                    ))}
                  </select>
                  {updatingId === application.id && (
                    <LoaderCircle
                      aria-label="Updating status"
                      className="animate-spin text-violet-300"
                      size={13}
                    />
                  )}
                  <button
                    aria-label={`Remove tracker for ${application.job?.title || "application"}`}
                    className="inline-flex size-9 items-center justify-center rounded-lg border border-white/[0.07] text-slate-500 hover:border-rose-300/20 hover:text-rose-200 disabled:opacity-50"
                    disabled={deletingId !== null || updatingId !== null}
                    onClick={() => void removeTracker(application)}
                    type="button"
                  >
                    {deletingId === application.id ? (
                      <LoaderCircle
                        aria-label="Removing tracker"
                        className="animate-spin"
                        size={13}
                      />
                    ) : (
                      <Trash2 aria-hidden="true" size={13} />
                    )}
                  </button>
                </div>
                <div className="lg:col-span-4">
                  <button
                    aria-expanded={expandedTimelineId === application.id}
                    className="inline-flex min-h-8 items-center gap-1.5 text-[10px] font-medium text-violet-300 hover:text-violet-200"
                    onClick={() => void toggleTimeline(application.id)}
                    type="button"
                  >
                    <Activity aria-hidden="true" size={13} />
                    {expandedTimelineId === application.id
                      ? "Hide activity"
                      : "View activity"}
                    <ChevronDown
                      aria-hidden="true"
                      className={
                        expandedTimelineId === application.id ? "rotate-180" : ""
                      }
                      size={13}
                    />
                  </button>
                </div>
                {expandedTimelineId === application.id && (
                  <section
                    aria-label={`Activity for ${application.job?.title || "application"}`}
                    className="min-w-0 rounded-xl border border-white/[0.06] bg-black/10 p-3 sm:p-4 lg:col-span-4"
                  >
                    <div className="mb-3 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
                      <div>
                        <h3 className="text-xs font-semibold text-slate-200">
                          Application activity
                        </h3>
                        <p className="mt-1 text-[10px] text-slate-500">
                          Stored events for this application, newest first
                        </p>
                      </div>
                      <label className="flex items-center gap-2 text-[10px] text-slate-500">
                        Filter events
                        <select
                          className="field-control max-w-48"
                          onChange={(event) =>
                            changeActivityFilter(
                              application.id,
                              event.target.value,
                            )
                          }
                          value={activityFilter}
                        >
                          <option value="all">All events</option>
                          {activityTypes.map(([value, label]) => (
                            <option key={value} value={value}>
                              {label}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    {activityErrors[application.id] ? (
                      <div className="flex flex-wrap items-center justify-between gap-2" role="alert">
                        <p className="text-xs text-rose-200">
                          {activityErrors[application.id]}
                        </p>
                        <button
                          className="text-xs text-violet-300 hover:text-violet-200"
                          onClick={() =>
                            void loadActivity(application.id, {
                              eventType:
                                activityFilter === "all"
                                  ? undefined
                                  : activityFilter,
                            })
                          }
                          type="button"
                        >
                          Retry
                        </button>
                      </div>
                    ) : activityLoadingId === application.id &&
                      !activityByApplication[application.id] ? (
                      <p className="py-5 text-center text-xs text-slate-500" role="status">
                        Loading application activity…
                      </p>
                    ) : activityByApplication[application.id]?.activities
                        ?.length ? (
                      <>
                        <ol className="space-y-3">
                          {activityByApplication[application.id].activities.map(
                            (activity) => (
                              <li
                                className="flex min-w-0 gap-2.5"
                                key={activity.id}
                              >
                                <span
                                  aria-hidden="true"
                                  className="mt-1 size-1.5 shrink-0 rounded-full bg-violet-300"
                                />
                                <div className="min-w-0 flex-1">
                                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                                    <p className="break-words text-[11px] font-medium text-slate-200">
                                      {activity.title}
                                    </p>
                                    <time
                                      className="text-[9px] text-slate-600"
                                      dateTime={activity.timestamp}
                                    >
                                      {formatDateTimeInZone(
                                        activity.timestamp,
                                        Intl.DateTimeFormat().resolvedOptions()
                                          .timeZone || "UTC",
                                      )}
                                    </time>
                                  </div>
                                  <p className="mt-1 whitespace-pre-wrap break-words text-[10px] leading-5 text-slate-400">
                                    {activity.description}
                                  </p>
                                </div>
                              </li>
                            ),
                          )}
                        </ol>
                        {activityByApplication[application.id].total >
                          activityByApplication[application.id].activities
                            .length && (
                          <button
                            className="mt-3 min-h-8 text-[10px] text-violet-300 hover:text-violet-200 disabled:opacity-50"
                            disabled={activityLoadingId === application.id}
                            onClick={() =>
                              void loadActivity(application.id, {
                                eventType:
                                  activityFilter === "all"
                                    ? undefined
                                    : activityFilter,
                                offset:
                                  activityByApplication[application.id]
                                    .activities.length,
                                append: true,
                              })
                            }
                            type="button"
                          >
                            Load more activity
                          </button>
                        )}
                      </>
                    ) : (
                      <p className="py-5 text-center text-xs text-slate-500">
                        No recorded activity for this application yet.
                      </p>
                    )}
                  </section>
                )}
              </article>
            ))}
          </div>
        ) : (
          !loadError && (
            <div className="px-5 py-12 text-center">
              <BriefcaseBusiness className="mx-auto text-slate-600" size={23} />
              <p className="mt-3 text-xs text-slate-400">
                {applications.length
                  ? "No applications match these filters."
                  : "No saved jobs in your tracker yet."}
              </p>
              {!applications.length && (
                <Link
                  className="mt-3 inline-block text-xs text-violet-300 hover:text-violet-200"
                  to="/job-search"
                >
                  Save a job to get started
                </Link>
              )}
            </div>
          )
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.05] px-4 py-3 sm:px-5">
          <p className="text-[10px] text-slate-600">
            Showing {filtered.length} of {applications.length} saved applications
          </p>
          <button
            className="inline-flex min-h-8 items-center gap-1.5 text-[10px] text-slate-500 hover:text-slate-300 disabled:opacity-50"
            disabled={loading}
            onClick={() => void refreshApplications()}
            type="button"
          >
            {loading ? (
              <LoaderCircle className="animate-spin" size={12} />
            ) : (
              <RefreshCw size={12} />
            )}
            Refresh
          </button>
        </div>
      </section>
    </>
  );
}
