import {
  AlertCircle,
  CalendarDays,
  Check,
  Clock3,
  ExternalLink,
  LoaderCircle,
  MapPin,
  Pencil,
  Plus,
  RefreshCw,
  Video,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import PageHeader from "../components/PageHeader.jsx";
import { getApplications } from "../services/jobService.js";
import {
  cancelInterview,
  completeInterview,
  createInterview,
  INTERVIEW_STATUSES,
  INTERVIEW_TYPES,
  listInterviews,
  rescheduleInterview,
  updateInterview,
} from "../services/interviewService.js";
import {
  formatDateTimeInZone,
  getZonedDateTimeInputValue,
  zonedDateTimeToIso,
} from "../utils/dateTime.js";

const PAGE_SIZE = 50;
const DEFAULT_TIMEZONE =
  Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const TIMEZONES =
  typeof Intl.supportedValuesOf === "function"
    ? Intl.supportedValuesOf("timeZone")
    : ["UTC"];
const STATUS_LABELS = Object.fromEntries(INTERVIEW_STATUSES);
const TYPE_LABELS = Object.fromEntries(INTERVIEW_TYPES);

function getErrorMessage(error) {
  const status = error?.response?.status;
  const message = error?.response?.data?.error?.message;
  if (status === 401) return "Your session expired. Sign in again to continue.";
  if (status === 404) return "This interview or application could not be found.";
  if (status === 409) return message || "This interview can no longer be changed.";
  if (status === 422) return message || "Review the interview details and try again.";
  if (status >= 500) return "The server could not complete this interview request.";
  if (error?.response) return message || "The interview request could not be completed.";
  return error?.message || "Could not reach the server. Check your connection.";
}

function defaultSchedule(timezone) {
  const now = new Date();
  const start = new Date(now.getTime() + 60 * 60 * 1000);
  start.setMinutes(Math.ceil(start.getMinutes() / 15) * 15, 0, 0);
  const end = new Date(start.getTime() + 60 * 60 * 1000);
  return {
    scheduled_start: getZonedDateTimeInputValue(start, timezone),
    scheduled_end: getZonedDateTimeInputValue(end, timezone),
  };
}

function emptyForm(applicationId = "") {
  const schedule = defaultSchedule(DEFAULT_TIMEZONE);
  return {
    application_id: applicationId,
    title: "",
    interview_type: "screening",
    ...schedule,
    timezone: DEFAULT_TIMEZONE,
    interviewer_name: "",
    interviewer_email: "",
    meeting_url: "",
    location: "",
    preparation_notes: "",
  };
}

function interviewForm(interview) {
  return {
    title: interview.title,
    interview_type: interview.interview_type,
    scheduled_start: getZonedDateTimeInputValue(
      new Date(interview.scheduled_start),
      interview.timezone,
    ),
    scheduled_end: getZonedDateTimeInputValue(
      new Date(interview.scheduled_end),
      interview.timezone,
    ),
    timezone: interview.timezone,
    interviewer_name: interview.interviewer_name || "",
    interviewer_email: interview.interviewer_email || "",
    meeting_url: interview.meeting_url || "",
    location: interview.location || "",
    preparation_notes: interview.preparation_notes || "",
  };
}

function schedulePayload(values) {
  return {
    scheduled_start: zonedDateTimeToIso(
      values.scheduled_start,
      values.timezone,
    ),
    scheduled_end: zonedDateTimeToIso(values.scheduled_end, values.timezone),
    timezone: values.timezone,
  };
}

function InterviewForm({
  mode,
  interview,
  applications,
  initialApplicationId,
  submitting,
  error,
  onCancel,
  onSubmit,
}) {
  const [values, setValues] = useState(() =>
    interview ? interviewForm(interview) : emptyForm(initialApplicationId),
  );
  const [validationError, setValidationError] = useState("");
  const isCreate = mode === "create";
  const isReschedule = mode === "reschedule";
  const isScheduleForm = isCreate || isReschedule;

  function setField(event) {
    const { name, value } = event.target;
    setValues((current) => ({ ...current, [name]: value }));
    setValidationError("");
  }

  function submit(event) {
    event.preventDefault();
    if (isScheduleForm) {
      try {
        const schedule = schedulePayload(values);
        if (
          new Date(schedule.scheduled_end) <=
          new Date(schedule.scheduled_start)
        ) {
          throw new Error("End time must be later than start time.");
        }
        onSubmit(
          isCreate
            ? {
                application_id: Number(values.application_id),
                title: values.title.trim(),
                interview_type: values.interview_type,
                ...schedule,
                interviewer_name: values.interviewer_name.trim() || null,
                interviewer_email: values.interviewer_email.trim() || null,
                meeting_url: values.meeting_url.trim() || null,
                location: values.location.trim() || null,
                preparation_notes: values.preparation_notes.trim() || null,
              }
            : schedule,
        );
      } catch (caught) {
        setValidationError(caught.message);
      }
      return;
    }

    onSubmit({
      title: values.title.trim(),
      interview_type: values.interview_type,
      interviewer_name: values.interviewer_name.trim() || null,
      interviewer_email: values.interviewer_email.trim() || null,
      meeting_url: values.meeting_url.trim() || null,
      location: values.location.trim() || null,
      preparation_notes: values.preparation_notes.trim() || null,
    });
  }

  const inputClass =
    "mt-1.5 min-h-10 w-full min-w-0 rounded-lg border border-white/[0.09] bg-[#171722] px-3 text-xs text-slate-200 outline-none focus:border-violet-400/50";
  const labelClass = "block min-w-0 text-[11px] font-medium text-slate-400";

  return (
    <form
      className="rounded-2xl border border-violet-400/20 bg-[#11111a] p-4 sm:p-5"
      onSubmit={submit}
    >
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">
            {isCreate
              ? "Schedule an interview"
              : isReschedule
                ? "Reschedule interview"
                : "Edit interview details"}
          </h2>
          <p className="mt-1 text-[11px] leading-5 text-slate-500">
            Times are entered in the selected timezone and saved with their
            timezone offset.
          </p>
        </div>
        <button
          aria-label="Close interview form"
          className="rounded-lg p-2 text-slate-500 hover:bg-white/[0.05]"
          onClick={onCancel}
          type="button"
        >
          <X size={15} />
        </button>
      </div>

      {isCreate && (
        <label className={labelClass}>
          Application
          <select
            className={inputClass}
            name="application_id"
            onChange={setField}
            required
            value={values.application_id}
          >
            <option value="">Select an application</option>
            {applications.map((application) => (
              <option key={application.id} value={application.id}>
                {application.job?.company} — {application.job?.title}
              </option>
            ))}
          </select>
        </label>
      )}

      {!isReschedule && (
        <>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <label className={labelClass}>
              Interview title
              <input
                className={inputClass}
                maxLength={255}
                name="title"
                onChange={setField}
                required
                value={values.title}
              />
            </label>
            <label className={labelClass}>
              Interview type
              <select
                className={inputClass}
                name="interview_type"
                onChange={setField}
                value={values.interview_type}
              >
                {INTERVIEW_TYPES.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {!isCreate && (
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <label className={labelClass}>
                Interviewer name
                <input
                  className={inputClass}
                  maxLength={255}
                  name="interviewer_name"
                  onChange={setField}
                  value={values.interviewer_name}
                />
              </label>
              <label className={labelClass}>
                Interviewer email
                <input
                  className={inputClass}
                  maxLength={320}
                  name="interviewer_email"
                  onChange={setField}
                  type="email"
                  value={values.interviewer_email}
                />
              </label>
            </div>
          )}
        </>
      )}

      {isScheduleForm && (
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <label className={labelClass}>
            Start
            <input
              className={inputClass}
              name="scheduled_start"
              onChange={setField}
              required
              type="datetime-local"
              value={values.scheduled_start}
            />
          </label>
          <label className={labelClass}>
            End
            <input
              className={inputClass}
              name="scheduled_end"
              onChange={setField}
              required
              type="datetime-local"
              value={values.scheduled_end}
            />
          </label>
          <label className={`${labelClass} sm:col-span-2`}>
            Timezone
            <select
              className={inputClass}
              name="timezone"
              onChange={(event) => {
                const newZone = event.target.value;
                setValues((previous) => ({
                  ...previous,
                  timezone: newZone,
                }));
                setValidationError("");
              }}
              value={values.timezone}
            >
              {!TIMEZONES.includes(values.timezone) && (
                <option value={values.timezone}>{values.timezone}</option>
              )}
              {TIMEZONES.map((timezone) => (
                <option key={timezone} value={timezone}>
                  {timezone}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}

      {!isReschedule && (
        <>
          {isCreate && (
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <label className={labelClass}>
                Interviewer name
                <input
                  className={inputClass}
                  maxLength={255}
                  name="interviewer_name"
                  onChange={setField}
                  value={values.interviewer_name}
                />
              </label>
              <label className={labelClass}>
                Interviewer email
                <input
                  className={inputClass}
                  maxLength={320}
                  name="interviewer_email"
                  onChange={setField}
                  type="email"
                  value={values.interviewer_email}
                />
              </label>
            </div>
          )}
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <label className={labelClass}>
              Meeting URL
              <input
                className={inputClass}
                maxLength={2048}
                name="meeting_url"
                onChange={setField}
                placeholder="https://..."
                type="url"
                value={values.meeting_url}
              />
            </label>
            <label className={labelClass}>
              Location
              <input
                className={inputClass}
                maxLength={512}
                name="location"
                onChange={setField}
                value={values.location}
              />
            </label>
          </div>
          <label className={`${labelClass} mt-3`}>
            Preparation notes
            <textarea
              className={`${inputClass} min-h-24 py-2`}
              maxLength={10000}
              name="preparation_notes"
              onChange={setField}
              value={values.preparation_notes}
            />
          </label>
        </>
      )}

      {(validationError || error) && (
        <p className="mt-3 text-xs text-rose-200" role="alert">
          {validationError || error}
        </p>
      )}
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        <button
          className="min-h-10 rounded-lg border border-white/[0.08] px-4 text-xs text-slate-300 hover:bg-white/[0.04]"
          onClick={onCancel}
          type="button"
        >
          Cancel
        </button>
        <button
          className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-violet-500 px-4 text-xs font-semibold text-white hover:bg-violet-400 disabled:opacity-50"
          disabled={submitting || (isCreate && applications.length === 0)}
          type="submit"
        >
          {submitting && <LoaderCircle className="animate-spin" size={14} />}
          {isCreate ? "Schedule interview" : isReschedule ? "Save new time" : "Save details"}
        </button>
      </div>
    </form>
  );
}

function InterviewCard({
  interview,
  onView,
  onEdit,
  onReschedule,
  onComplete,
  onCancel,
  busy,
}) {
  return (
    <article className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[10px] font-medium uppercase tracking-wide text-violet-300">
            {TYPE_LABELS[interview.interview_type]} ·{" "}
            {STATUS_LABELS[interview.status]}
          </p>
          <h2 className="mt-1 break-words text-sm font-semibold text-slate-100">
            {interview.title}
          </h2>
          <p className="mt-1 break-words text-xs text-slate-400">
            {interview.application.company} · {interview.application.job_title}
          </p>
        </div>
        <button
          className="min-h-9 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-300 hover:bg-white/[0.04]"
          onClick={() => onView(interview)}
          type="button"
        >
          Details
        </button>
      </div>
      <div className="mt-4 flex flex-wrap gap-x-5 gap-y-2 text-[11px] text-slate-400">
        <span className="inline-flex items-center gap-1.5">
          <CalendarDays aria-hidden="true" size={13} />
          {formatDateTimeInZone(interview.scheduled_start, interview.timezone)}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <Clock3 aria-hidden="true" size={13} />
          {formatDateTimeInZone(interview.scheduled_end, interview.timezone)}
        </span>
        {interview.location && (
          <span className="inline-flex items-center gap-1.5">
            <MapPin aria-hidden="true" size={13} />
            {interview.location}
          </span>
        )}
        {interview.meeting_url && (
          <a
            className="inline-flex items-center gap-1.5 text-violet-300 hover:text-violet-200"
            href={interview.meeting_url}
            rel="noreferrer"
            target="_blank"
          >
            <Video aria-hidden="true" size={13} />
            Join meeting
            <ExternalLink aria-hidden="true" size={11} />
          </a>
        )}
      </div>
      {["scheduled", "rescheduled"].includes(interview.status) && (
        <div className="mt-4 flex flex-wrap gap-2 border-t border-white/[0.06] pt-3">
          <button
            className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-300 hover:bg-white/[0.04]"
            disabled={busy}
            onClick={() => onEdit(interview)}
            type="button"
          >
            <Pencil size={12} /> Edit
          </button>
          <button
            className="min-h-9 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-300 hover:bg-white/[0.04]"
            disabled={busy}
            onClick={() => onReschedule(interview)}
            type="button"
          >
            Reschedule
          </button>
          <button
            className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-emerald-400/20 px-3 text-[11px] text-emerald-200 hover:bg-emerald-400/[0.06] disabled:opacity-50"
            disabled={busy}
            onClick={() => onComplete(interview)}
            type="button"
          >
            {busy ? (
              <LoaderCircle className="animate-spin" size={12} />
            ) : (
              <Check size={12} />
            )}
            Complete
          </button>
          <button
            className="min-h-9 rounded-lg border border-rose-400/20 px-3 text-[11px] text-rose-200 hover:bg-rose-400/[0.06]"
            disabled={busy}
            onClick={() => onCancel(interview)}
            type="button"
          >
            Cancel interview
          </button>
        </div>
      )}
    </article>
  );
}

export default function InterviewsPage() {
  const [searchParams] = useSearchParams();
  const preselectedApplicationId = searchParams.get("application_id") || "";
  const [interviews, setInterviews] = useState([]);
  const [applications, setApplications] = useState([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [formMode, setFormMode] = useState(null);
  const [formError, setFormError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [selectedInterview, setSelectedInterview] = useState(null);
  const detailsDialogRef = useRef(null);
  const previousFocusRef = useRef(null);
  const [category, setCategory] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [typeFilter, setTypeFilter] = useState("all");
  const [sort, setSort] = useState("asc");

  function openInterviewDetails(interview) {
    previousFocusRef.current = document.activeElement;
    setSelectedInterview(interview);
  }

  useEffect(() => {
    if (!selectedInterview) {
      previousFocusRef.current?.focus?.();
      previousFocusRef.current = null;
      return undefined;
    }

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const dialog = detailsDialogRef.current;
    const focusableElements = () =>
      Array.from(
        dialog?.querySelectorAll(
          'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
        ) || [],
      ).filter((element) => element.getClientRects().length > 0);
    focusableElements()[0]?.focus();

    function handleDialogKeyDown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        setSelectedInterview(null);
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = focusableElements();
      if (!focusable.length) {
        event.preventDefault();
        dialog?.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleDialogKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", handleDialogKeyDown);
      previousFocusRef.current?.focus?.();
      previousFocusRef.current = null;
    };
  }, [selectedInterview]);

  const refresh = useCallback(
    async ({ signal, append = false, requestedOffset = 0 } = {}) => {
      if (append) setLoadingMore(true);
      else setLoading(true);
      setLoadError("");
      try {
        const [interviewResponse, applicationResponse] = await Promise.all([
          listInterviews({
            status: statusFilter === "all" ? undefined : statusFilter,
            interview_type: typeFilter === "all" ? undefined : typeFilter,
            sort,
            limit: PAGE_SIZE,
            offset: requestedOffset,
            signal,
          }),
          getApplications({ signal }),
        ]);
        setInterviews((current) =>
          append
            ? [...current, ...interviewResponse.interviews]
            : interviewResponse.interviews,
        );
        setApplications(applicationResponse.applications);
        setTotal(interviewResponse.total);
        setOffset(requestedOffset + interviewResponse.interviews.length);
      } catch (error) {
        if (error?.code !== "ERR_CANCELED") setLoadError(getErrorMessage(error));
      } finally {
        setLoading(false);
        setLoadingMore(false);
      }
    },
    [sort, statusFilter, typeFilter],
  );

  useEffect(() => {
    const controller = new AbortController();
    setInterviews([]);
    setOffset(0);
    void refresh({ signal: controller.signal });
    return () => controller.abort();
  }, [refresh]);

  const visibleInterviews = useMemo(() => {
    const now = Date.now();
    return interviews.filter((interview) => {
      if (category === "upcoming") {
        return (
          ["scheduled", "rescheduled"].includes(interview.status) &&
          new Date(interview.scheduled_start).getTime() >= now
        );
      }
      return category === "all" || interview.status === category;
    });
  }, [category, interviews]);

  const counts = useMemo(() => {
    const now = Date.now();
    return {
      upcoming: interviews.filter(
        (interview) =>
          ["scheduled", "rescheduled"].includes(interview.status) &&
          new Date(interview.scheduled_start).getTime() >= now,
      ).length,
      completed: interviews.filter((item) => item.status === "completed").length,
      cancelled: interviews.filter((item) => item.status === "cancelled").length,
    };
  }, [interviews]);

  async function submitForm(payload) {
    if (submitting) return;
    setSubmitting(true);
    setFormError("");
    setActionError("");
    try {
      if (formMode.type === "create") {
        await createInterview(payload);
        setNotice("Interview scheduled.");
      } else if (formMode.type === "edit") {
        await updateInterview(formMode.interview.id, payload);
        setNotice("Interview details updated.");
      } else {
        await rescheduleInterview(formMode.interview.id, payload);
        setNotice("Interview rescheduled.");
      }
      setFormMode(null);
      await refresh();
    } catch (error) {
      setFormError(getErrorMessage(error));
    } finally {
      setSubmitting(false);
    }
  }

  async function changeLifecycle(interview, action) {
    if (busyId !== null) return;
    if (
      action === "cancel" &&
      !window.confirm(`Cancel "${interview.title}"?`)
    ) {
      return;
    }
    setBusyId(interview.id);
    setActionError("");
    setNotice("");
    try {
      if (action === "complete") {
        await completeInterview(interview.id);
        setNotice("Interview marked completed.");
      } else {
        await cancelInterview(interview.id);
        setNotice("Interview cancelled.");
      }
      await refresh();
      if (selectedInterview?.id === interview.id) {
        setSelectedInterview(null);
      }
    } catch (error) {
      setActionError(getErrorMessage(error));
    } finally {
      setBusyId(null);
    }
  }

  function openForm(type, interview = null) {
    setFormError("");
    setFormMode({ type, interview });
    setSelectedInterview(null);
  }

  return (
    <>
      <PageHeader
        eyebrow="Prepare with confidence"
        title="Interviews"
        description="Schedule interviews, keep preparation details together, and track each meeting through completion."
        action={
          <button
            className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-violet-500 px-4 text-xs font-semibold text-white hover:bg-violet-400"
            onClick={() => openForm("create")}
            type="button"
          >
            <Plus size={15} /> Schedule interview
          </button>
        }
      />

      {notice && (
        <p
          className="mb-4 rounded-xl border border-emerald-400/20 bg-emerald-400/[0.05] px-4 py-3 text-xs text-emerald-200"
          role="status"
        >
          {notice}
        </p>
      )}
      {(actionError || loadError) && (
        <div
          className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-400/15 bg-rose-400/[0.04] px-4 py-3"
          role="alert"
        >
          <p className="flex items-center gap-2 text-xs text-rose-200">
            <AlertCircle size={14} /> {actionError || loadError}
          </p>
          {loadError && (
            <button
              className="min-h-8 rounded-lg border border-rose-300/20 px-3 text-[11px] text-rose-100"
              onClick={() => void refresh()}
              type="button"
            >
              Retry
            </button>
          )}
        </div>
      )}

      <section
        aria-label="Interview counts"
        className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-4"
      >
        {[
          ["Total interviews", total],
          ["Upcoming loaded", counts.upcoming],
          ["Completed loaded", counts.completed],
          ["Cancelled loaded", counts.cancelled],
        ].map(([label, count]) => (
          <article
            className="rounded-xl border border-white/[0.07] bg-[#11111a] px-4 py-3.5"
            key={label}
          >
            <p className="text-[10px] text-slate-500">{label}</p>
            <p className="mt-2 text-xl font-semibold text-slate-100">
              {loading ? "—" : count}
            </p>
          </article>
        ))}
      </section>

      {formMode && (
        <section className="mb-5">
          <InterviewForm
            applications={applications}
            error={formError}
            initialApplicationId={preselectedApplicationId}
            interview={formMode.interview}
            key={`${formMode.type}-${formMode.interview?.id || "new"}-${formMode.interview?.updated_at || ""}-${preselectedApplicationId}`}
            mode={formMode.type}
            onCancel={() => setFormMode(null)}
            onSubmit={submitForm}
            submitting={submitting}
          />
        </section>
      )}

      <section className="overflow-hidden rounded-2xl border border-white/[0.07] bg-[#11111a]">
        <div className="flex flex-col gap-3 border-b border-white/[0.06] p-4 sm:flex-row sm:items-end sm:justify-between sm:px-5">
          <div className="flex flex-wrap gap-1" aria-label="Interview group">
            {[
              ["all", "All"],
              ["upcoming", "Upcoming"],
              ["completed", "Completed"],
              ["cancelled", "Cancelled"],
            ].map(([value, label]) => (
              <button
                aria-pressed={category === value}
                className={`min-h-9 rounded-lg px-3 text-[11px] ${
                  category === value
                    ? "bg-violet-400/15 text-violet-200"
                    : "text-slate-500 hover:bg-white/[0.04]"
                }`}
                key={value}
                onClick={() => setCategory(value)}
                type="button"
              >
                {label}
              </button>
            ))}
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            <label className="text-[10px] text-slate-500">
              Status
              <select
                className="mt-1 min-h-9 w-full rounded-lg border border-white/[0.08] bg-[#171722] px-2 text-[11px] text-slate-200"
                onChange={(event) => setStatusFilter(event.target.value)}
                value={statusFilter}
              >
                <option value="all">All statuses</option>
                {INTERVIEW_STATUSES.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-[10px] text-slate-500">
              Type
              <select
                className="mt-1 min-h-9 w-full rounded-lg border border-white/[0.08] bg-[#171722] px-2 text-[11px] text-slate-200"
                onChange={(event) => setTypeFilter(event.target.value)}
                value={typeFilter}
              >
                <option value="all">All types</option>
                {INTERVIEW_TYPES.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-[10px] text-slate-500">
              Date order
              <select
                className="mt-1 min-h-9 w-full rounded-lg border border-white/[0.08] bg-[#171722] px-2 text-[11px] text-slate-200"
                onChange={(event) => setSort(event.target.value)}
                value={sort}
              >
                <option value="asc">Soonest first</option>
                <option value="desc">Latest first</option>
              </select>
            </label>
          </div>
        </div>

        {loading && interviews.length === 0 ? (
          <div className="flex items-center justify-center gap-2 px-5 py-14 text-xs text-slate-500" role="status">
            <LoaderCircle className="animate-spin" size={15} />
            Loading interviews…
          </div>
        ) : visibleInterviews.length ? (
          <div className="grid gap-3 p-4 sm:p-5">
            {visibleInterviews.map((interview) => (
              <InterviewCard
                busy={busyId === interview.id}
                interview={interview}
                key={interview.id}
                onCancel={(item) => void changeLifecycle(item, "cancel")}
                onComplete={(item) => void changeLifecycle(item, "complete")}
                onEdit={(item) => openForm("edit", item)}
                onReschedule={(item) => openForm("reschedule", item)}
                onView={openInterviewDetails}
              />
            ))}
          </div>
        ) : (
          !loadError && (
            <div className="px-5 py-14 text-center">
              <CalendarDays className="mx-auto text-slate-600" size={24} />
              <p className="mt-3 text-xs text-slate-400">
                {category === "upcoming"
                  ? "No upcoming interviews in this view."
                  : category === "completed"
                    ? "No completed interviews yet."
                    : category === "cancelled"
                      ? "No cancelled interviews."
                      : "No interviews match these filters."}
              </p>
              {applications.length === 0 ? (
                <Link
                  className="mt-3 inline-flex min-h-9 items-center text-xs text-violet-300"
                  to="/applications"
                >
                  Add an application first
                </Link>
              ) : (
                <button
                  className="mt-3 min-h-9 text-xs text-violet-300"
                  onClick={() => openForm("create")}
                  type="button"
                >
                  Schedule your first interview
                </button>
              )}
            </div>
          )
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.05] px-4 py-3 sm:px-5">
          <p className="text-[10px] text-slate-600">
            Showing {interviews.length} of {total} interviews
          </p>
          <div className="flex items-center gap-3">
            {offset < total && (
              <button
                className="min-h-8 text-[10px] text-violet-300 disabled:opacity-50"
                disabled={loadingMore}
                onClick={() =>
                  void refresh({ append: true, requestedOffset: offset })
                }
                type="button"
              >
                {loadingMore ? "Loading…" : "Load more"}
              </button>
            )}
            <button
              aria-label="Refresh interviews"
              className="inline-flex min-h-8 items-center gap-1.5 text-[10px] text-slate-500 hover:text-slate-300"
              disabled={loading}
              onClick={() => void refresh()}
              type="button"
            >
              <RefreshCw size={12} /> Refresh
            </button>
          </div>
        </div>
      </section>

      {selectedInterview && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 p-0 sm:items-center sm:p-5"
          onClick={(event) => {
            if (event.target === event.currentTarget) setSelectedInterview(null);
          }}
          role="presentation"
        >
          <section
            aria-labelledby="interview-detail-title"
            aria-modal="true"
            className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-t-2xl border border-white/[0.08] bg-[#11111a] p-5 sm:rounded-2xl"
            ref={detailsDialogRef}
            role="dialog"
            tabIndex={-1}
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-[10px] uppercase tracking-wide text-violet-300">
                  {TYPE_LABELS[selectedInterview.interview_type]} ·{" "}
                  {STATUS_LABELS[selectedInterview.status]}
                </p>
                <h2
                  className="mt-1 break-words text-lg font-semibold text-white"
                  id="interview-detail-title"
                >
                  {selectedInterview.title}
                </h2>
                <p className="mt-1 text-xs text-slate-400">
                  {selectedInterview.application.company} ·{" "}
                  {selectedInterview.application.job_title}
                </p>
              </div>
              <button
                aria-label="Close interview details"
                className="rounded-lg p-2 text-slate-400 hover:bg-white/[0.05]"
                onClick={() => setSelectedInterview(null)}
                type="button"
              >
                <X size={16} />
              </button>
            </div>
            <dl className="mt-5 grid gap-4 sm:grid-cols-2">
              {[
                [
                  "Start",
                  formatDateTimeInZone(
                    selectedInterview.scheduled_start,
                    selectedInterview.timezone,
                  ),
                ],
                [
                  "End",
                  formatDateTimeInZone(
                    selectedInterview.scheduled_end,
                    selectedInterview.timezone,
                  ),
                ],
                ["Timezone", selectedInterview.timezone],
                ["Interviewer", selectedInterview.interviewer_name || "Not provided"],
                ["Interviewer email", selectedInterview.interviewer_email || "Not provided"],
                ["Location", selectedInterview.location || "Not provided"],
              ].map(([label, value]) => (
                <div className="min-w-0" key={label}>
                  <dt className="text-[10px] text-slate-500">{label}</dt>
                  <dd className="mt-1 break-words text-xs text-slate-200">{value}</dd>
                </div>
              ))}
              <div className="sm:col-span-2">
                <dt className="text-[10px] text-slate-500">Meeting URL</dt>
                <dd className="mt-1 break-all text-xs text-violet-300">
                  {selectedInterview.meeting_url ? (
                    <a
                      href={selectedInterview.meeting_url}
                      rel="noreferrer"
                      target="_blank"
                    >
                      {selectedInterview.meeting_url}
                    </a>
                  ) : (
                    "Not provided"
                  )}
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-[10px] text-slate-500">Preparation notes</dt>
                <dd className="mt-1 whitespace-pre-wrap break-words text-xs leading-5 text-slate-200">
                  {selectedInterview.preparation_notes || "No preparation notes."}
                </dd>
              </div>
            </dl>
            {["scheduled", "rescheduled"].includes(selectedInterview.status) && (
              <div className="mt-5 flex flex-wrap justify-end gap-2 border-t border-white/[0.06] pt-4">
                <button
                  className="min-h-9 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-300"
                  onClick={() => openForm("edit", selectedInterview)}
                  type="button"
                >
                  Edit details
                </button>
                <button
                  className="min-h-9 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-300"
                  onClick={() => openForm("reschedule", selectedInterview)}
                  type="button"
                >
                  Reschedule
                </button>
                <button
                  className="min-h-9 rounded-lg bg-emerald-500/15 px-3 text-[11px] text-emerald-200"
                  onClick={() => void changeLifecycle(selectedInterview, "complete")}
                  type="button"
                >
                  Mark completed
                </button>
                <button
                  className="min-h-9 rounded-lg bg-rose-500/10 px-3 text-[11px] text-rose-200"
                  onClick={() => void changeLifecycle(selectedInterview, "cancel")}
                  type="button"
                >
                  Cancel interview
                </button>
              </div>
            )}
          </section>
        </div>
      )}
    </>
  );
}
