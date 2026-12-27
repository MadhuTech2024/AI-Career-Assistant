import {
  AlertCircle,
  Bell,
  BellOff,
  BellRing,
  CalendarClock,
  Check,
  Clock3,
  LoaderCircle,
  Pencil,
  Plus,
  RefreshCw,
  RotateCcw,
  Trash2,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import PageHeader from "../components/PageHeader.jsx";
import { getApplications } from "../services/jobService.js";
import {
  cancelReminder,
  completeReminder,
  createReminder,
  deleteReminder,
  listReminders,
  REMINDER_STATES,
  REMINDER_TYPES,
  restoreReminder,
  snoozeReminder,
  updateReminder,
} from "../services/reminderService.js";
import {
  getNotificationPermission,
  isBrowserNotificationsEnabled,
  isSoundMuted,
  playReminderChime,
  requestBrowserNotificationPermission,
  setBrowserNotificationsEnabled,
  setSoundMuted,
} from "../utils/reminderAlerts.js";
import {
  formatDateTimeInZone,
  getZonedDateTimeInputValue,
  zonedDateTimeToIso,
} from "../utils/dateTime.js";

const PAGE_SIZE = 50;
const DEFAULT_TIMEZONE =
  Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const TYPE_LABELS = Object.fromEntries(REMINDER_TYPES);
const STATE_LABELS = Object.fromEntries(REMINDER_STATES);

function getErrorMessage(error) {
  const status = error?.response?.status;
  const detail = error?.response?.data?.detail;
  const message =
    (typeof detail === "string" ? detail : detail?.message) ||
    error?.response?.data?.error?.message;
  if (status === 401) return "Your session expired. Sign in again to continue.";
  if (status === 403 || status === 404)
    return "This reminder or application could not be found.";
  if (status === 409) return message || "This reminder can no longer be changed.";
  if (status === 422) return message || "Review the reminder details and try again.";
  if (status >= 500) return "The server could not complete this reminder request.";
  if (error?.response) return message || "The reminder request could not be completed.";
  return "Could not reach the server. Check your connection.";
}

function initialReminderTime(timezone) {
  const start = new Date(Date.now() + 60 * 60 * 1000);
  start.setMinutes(Math.ceil(start.getMinutes() / 15) * 15, 0, 0);
  return getZonedDateTimeInputValue(start, timezone);
}

function emptyForm(applicationId = "") {
  return {
    application_id: applicationId,
    title: "",
    description: "",
    reminder_type: "custom",
    remind_at: initialReminderTime(DEFAULT_TIMEZONE),
    timezone: DEFAULT_TIMEZONE,
  };
}

function reminderForm(reminder) {
  return {
    application_id: reminder.application_id || "",
    title: reminder.title,
    description: reminder.description || "",
    reminder_type: reminder.reminder_type,
    remind_at: getZonedDateTimeInputValue(
      new Date(reminder.remind_at),
      reminder.timezone,
    ),
    timezone: reminder.timezone,
  };
}

function ReminderForm({
  reminder,
  applications,
  submitting,
  onCancel,
  onSubmit,
}) {
  const [values, setValues] = useState(() =>
    reminder ? reminderForm(reminder) : emptyForm(),
  );
  const [validationError, setValidationError] = useState("");

  function setField(event) {
    const { name, value } = event.target;
    setValues((current) => ({ ...current, [name]: value }));
    setValidationError("");
  }

  function submit(event) {
    event.preventDefault();
    try {
      if (!values.timezone.trim()) {
        throw new Error("Enter an IANA timezone, such as America/New_York.");
      }
      const payload = {
        title: values.title.trim(),
        description: values.description.trim() || null,
        reminder_type: values.reminder_type,
        remind_at: zonedDateTimeToIso(
          values.remind_at,
          values.timezone.trim(),
        ),
        timezone: values.timezone.trim(),
      };
      if (!reminder) {
        payload.application_id = values.application_id
          ? Number(values.application_id)
          : null;
      }
      onSubmit(payload);
    } catch (error) {
      setValidationError(error.message);
    }
  }

  return (
    <form
      aria-label={reminder ? "Edit reminder" : "Create reminder"}
      className="space-y-4 rounded-2xl border border-violet-400/20 bg-violet-400/[0.04] p-4 sm:p-5"
      onSubmit={submit}
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">
            {reminder ? "Edit reminder" : "New reminder"}
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Reminders are surfaced in this app; no email is sent.
          </p>
        </div>
        <button
          aria-label="Close reminder form"
          className="rounded-lg p-2 text-slate-400 hover:bg-white/5 hover:text-white"
          onClick={onCancel}
          type="button"
        >
          <X size={16} />
        </button>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="space-y-1.5 text-xs text-slate-400">
          Title
          <input
            autoComplete="off"
            className="field-control w-full"
            maxLength={255}
            name="title"
            onChange={setField}
            required
            value={values.title}
          />
        </label>
        <label className="space-y-1.5 text-xs text-slate-400">
          Type
          <select
            className="field-control w-full"
            name="reminder_type"
            onChange={setField}
            value={values.reminder_type}
          >
            {REMINDER_TYPES.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {!reminder && (
          <label className="space-y-1.5 text-xs text-slate-400">
            Application (optional)
            <select
              className="field-control w-full"
              name="application_id"
              onChange={setField}
              value={values.application_id}
            >
              <option value="">General reminder</option>
              {applications.map((application) => (
                <option key={application.id} value={application.id}>
                  {application.job?.title || "Application"}{" "}
                  {application.job?.company
                    ? `· ${application.job.company}`
                    : ""}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="space-y-1.5 text-xs text-slate-400">
          Reminder date and time
          <input
            className="field-control w-full"
            name="remind_at"
            onChange={setField}
            required
            type="datetime-local"
            value={values.remind_at}
          />
        </label>
        <label className="space-y-1.5 text-xs text-slate-400">
          Timezone
          <input
            autoComplete="off"
            className="field-control w-full"
            maxLength={64}
            name="timezone"
            onChange={setField}
            placeholder="America/New_York"
            required
            value={values.timezone}
          />
        </label>
        <label className="space-y-1.5 text-xs text-slate-400 sm:col-span-2">
          Description (optional)
          <textarea
            className="field-control min-h-20 w-full resize-y"
            maxLength={10000}
            name="description"
            onChange={setField}
            value={values.description}
          />
        </label>
      </div>

      {validationError && (
        <p className="text-xs text-rose-300" role="alert">
          {validationError}
        </p>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <button className="button-secondary" onClick={onCancel} type="button">
          Cancel
        </button>
        <button className="button-primary" disabled={submitting} type="submit">
          {submitting ? (
            <LoaderCircle aria-hidden="true" className="animate-spin" size={15} />
          ) : (
            <Check aria-hidden="true" size={15} />
          )}
          {reminder ? "Save changes" : "Create reminder"}
        </button>
      </div>
    </form>
  );
}

function ReminderCard({
  reminder,
  highlighted,
  busy,
  onEdit,
  onComplete,
  onSnooze,
  onCancel,
  onDelete,
  onRestore,
}) {
  const isPending = reminder.status === "pending";
  const isSnoozed = isPending && reminder.state === "snoozed";
  const dueAt = reminder.actionable_at || reminder.remind_at;
  const dueState = reminder.state;

  return (
    <article
      className={`rounded-2xl border bg-[#11111a] p-4 transition sm:p-5 ${
        highlighted
          ? "border-violet-300/50 ring-2 ring-violet-400/20"
          : "border-white/[0.07]"
      }`}
      id={`reminder-${reminder.id}`}
    >
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="break-words text-sm font-semibold text-slate-100">
              {reminder.title}
            </h2>
            <span className="rounded-full border border-white/10 px-2 py-0.5 text-[10px] text-slate-400">
              {TYPE_LABELS[reminder.reminder_type] || reminder.reminder_type}
            </span>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] ${
                dueState === "overdue"
                  ? "bg-rose-400/10 text-rose-300"
                  : dueState === "due"
                    ? "bg-amber-400/10 text-amber-200"
                    : dueState === "completed"
                      ? "bg-emerald-400/10 text-emerald-300"
                      : "bg-slate-400/10 text-slate-300"
              }`}
            >
              {STATE_LABELS[dueState] || dueState}
            </span>
          </div>
          <p className="mt-2 flex items-center gap-2 text-xs text-slate-400">
            <CalendarClock aria-hidden="true" size={14} />
            <time dateTime={dueAt}>
              {formatDateTimeInZone(dueAt, reminder.timezone)}
            </time>
            <span className="text-slate-600">{reminder.timezone}</span>
          </p>
          {reminder.description && (
            <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-6 text-slate-400">
              {reminder.description}
            </p>
          )}
          {reminder.application && (
            <Link
              className="mt-3 inline-flex max-w-full flex-wrap gap-x-1 text-xs text-violet-300 hover:text-violet-200"
              to={`/applications?application_id=${reminder.application.id}`}
            >
              <span className="truncate">{reminder.application.job_title}</span>
              <span className="text-slate-500">
                at {reminder.application.company}
              </span>
            </Link>
          )}
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          {isPending && (
            <>
              <button
                aria-label={`Edit ${reminder.title}`}
                className="button-secondary"
                disabled={busy}
                onClick={() => onEdit(reminder)}
                type="button"
              >
                <Pencil aria-hidden="true" size={14} />
                <span className="sm:hidden">Edit</span>
              </button>
              <button
                className="button-secondary"
                disabled={busy}
                onClick={() => onSnooze(reminder, 15 * 60 * 1000, "15 minutes")}
                type="button"
              >
                <Clock3 aria-hidden="true" size={14} />
                15m
              </button>
              <button
                className="button-secondary"
                disabled={busy}
                onClick={() => onSnooze(reminder, 60 * 60 * 1000, "1 hour")}
                type="button"
              >
                1h
              </button>
              <button
                className="button-secondary"
                disabled={busy}
                onClick={() => onSnooze(reminder, 24 * 60 * 60 * 1000, "1 day")}
                type="button"
              >
                Snooze 1 day
              </button>
              <button
                className="button-secondary"
                disabled={busy}
                onClick={() => onComplete(reminder)}
                type="button"
              >
                <Check aria-hidden="true" size={14} />
                Complete
              </button>
              {isSnoozed && (
                <button
                  className="button-secondary"
                  disabled={busy}
                  onClick={() => onRestore(reminder)}
                  type="button"
                >
                  <RotateCcw aria-hidden="true" size={14} />
                  Undo snooze
                </button>
              )}
              <button
                aria-label={`Cancel ${reminder.title}`}
                className="button-secondary text-rose-300 hover:text-rose-200"
                disabled={busy}
                onClick={() => onCancel(reminder)}
                type="button"
              >
                <X aria-hidden="true" size={14} />
                <span className="sm:hidden">Cancel</span>
              </button>
              <button
                aria-label={`Delete ${reminder.title}`}
                className="button-secondary text-rose-300 hover:text-rose-200"
                disabled={busy}
                onClick={() => onDelete(reminder)}
                type="button"
              >
                <Trash2 aria-hidden="true" size={14} />
                <span className="sm:hidden">Delete</span>
              </button>
            </>
          )}
        </div>
      </div>
    </article>
  );
}

export default function RemindersPage() {
  const [searchParams] = useSearchParams();
  const highlightedId = Number(searchParams.get("reminder_id")) || null;
  const requestedState = searchParams.get("state");
  const [state, setState] = useState(
    REMINDER_STATES.some(([value]) => value === requestedState)
      ? requestedState
      : "all",
  );
  const [type, setType] = useState("all");
  const [sort, setSort] = useState("asc");
  const [reminders, setReminders] = useState([]);
  const [total, setTotal] = useState(0);
  const [applications, setApplications] = useState([]);
  const [applicationsError, setApplicationsError] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [formReminder, setFormReminder] = useState(undefined);
  const [formOpen, setFormOpen] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [soundMuted, setSoundMutedState] = useState(() => isSoundMuted());
  const [soundStatus, setSoundStatus] = useState("");
  const [notifPermission, setNotifPermission] = useState(() =>
    getNotificationPermission(),
  );
  const [browserNotifsOn, setBrowserNotifsOn] = useState(() =>
    isBrowserNotificationsEnabled(),
  );

  useEffect(() => {
    const syncMute = (event) => {
      if (typeof event?.detail?.muted === "boolean") {
        setSoundMutedState(event.detail.muted);
      }
    };
    window.addEventListener("reminders:mute-changed", syncMute);
    return () => window.removeEventListener("reminders:mute-changed", syncMute);
  }, []);

  function toggleSoundMute() {
    const next = !soundMuted;
    setSoundMutedState(next);
    setSoundMuted(next);
    setSoundStatus(next ? "Reminder sound muted." : "Reminder sound enabled.");
    window.dispatchEvent(
      new CustomEvent("reminders:mute-changed", { detail: { muted: next } }),
    );
  }

  async function handleTestSound() {
    const result = await playReminderChime({ force: true });
    if (result.played) {
      setSoundStatus("Test chime played successfully.");
    } else if (result.reason === "unsupported") {
      setSoundStatus("Your browser does not support Web Audio playback.");
    } else {
      setSoundStatus(
        "Audio could not play yet. Interact with the page and click Test sound again.",
      );
    }
  }

  async function handleToggleBrowserNotifications() {
    if (notifPermission === "unsupported") {
      setSoundStatus("Browser notifications are not supported in this browser.");
      return;
    }
    if (browserNotifsOn && notifPermission === "granted") {
      setBrowserNotificationsEnabled(false);
      setBrowserNotifsOn(false);
      setSoundStatus("Browser notifications disabled.");
      return;
    }
    if (notifPermission === "granted") {
      setBrowserNotificationsEnabled(true);
      setBrowserNotifsOn(true);
      setSoundStatus("Browser notifications enabled.");
      return;
    }
    const result = await requestBrowserNotificationPermission();
    setNotifPermission(result);
    if (result === "granted") {
      setBrowserNotificationsEnabled(true);
      setBrowserNotifsOn(true);
      setSoundStatus("Browser notifications enabled.");
    } else if (result === "denied") {
      setBrowserNotificationsEnabled(false);
      setBrowserNotifsOn(false);
      setSoundStatus(
        "Browser notification permission was denied. Enable it in browser site settings.",
      );
    }
  }

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const reminderResponse = await listReminders({
        state,
        reminder_type: type === "all" ? undefined : type,
        sort,
        limit: PAGE_SIZE,
        offset: 0,
      });
      setReminders(reminderResponse.reminders);
      setTotal(reminderResponse.total);
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, [sort, state, type]);

  useEffect(() => {
    load();
  }, [load]);

  const loadApplications = useCallback(async () => {
    setApplicationsError("");
    try {
      const response = await getApplications();
      setApplications(response.applications);
    } catch (caught) {
      setApplicationsError(getErrorMessage(caught));
    }
  }, []);

  useEffect(() => {
    loadApplications();
  }, [loadApplications]);

  const countText = useMemo(
    () => `${total} ${total === 1 ? "reminder" : "reminders"}`,
    [total],
  );

  async function submitReminder(payload) {
    setSubmitting(true);
    setActionError("");
    setNotice("");
    try {
      if (formReminder) {
        await updateReminder(formReminder.id, payload);
        setNotice("Reminder updated.");
      } else {
        await createReminder(payload);
        setNotice("Reminder created.");
      }
      setFormOpen(false);
      setFormReminder(undefined);
      await load();
    } catch (caught) {
      setActionError(getErrorMessage(caught));
    } finally {
      setSubmitting(false);
    }
  }

  async function performAction(reminder, action, successMessage) {
    setBusyId(reminder.id);
    setActionError("");
    setNotice("");
    try {
      await action();
      setNotice(successMessage);
      await load();
    } catch (caught) {
      setActionError(getErrorMessage(caught));
    } finally {
      setBusyId(null);
    }
  }

  async function loadMore() {
    setLoadingMore(true);
    setActionError("");
    try {
      const response = await listReminders({
        state,
        reminder_type: type === "all" ? undefined : type,
        sort,
        limit: PAGE_SIZE,
        offset: reminders.length,
      });
      setReminders((current) => [...current, ...response.reminders]);
      setTotal(response.total);
    } catch (caught) {
      setActionError(getErrorMessage(caught));
    } finally {
      setLoadingMore(false);
    }
  }

  function handleCancel(reminder) {
    if (!window.confirm(`Cancel "${reminder.title}"?`)) return;
    performAction(
      reminder,
      () => cancelReminder(reminder.id),
      "Reminder cancelled.",
    );
  }

  function handleDelete(reminder) {
    if (!window.confirm(`Delete "${reminder.title}"? This marks the reminder cancelled.`)) return;
    performAction(
      reminder,
      () => deleteReminder(reminder.id),
      "Reminder deleted.",
    );
  }

  function handleSnooze(reminder, delayMs = 24 * 60 * 60 * 1000, label = "1 day") {
    const timezone = reminder.timezone;
    const snoozedUntil = new Date(Date.now() + delayMs);
    try {
      const localInput = getZonedDateTimeInputValue(snoozedUntil, timezone);
      const iso = zonedDateTimeToIso(localInput, timezone);
      performAction(
        reminder,
        () => snoozeReminder(reminder.id, iso),
        `Reminder snoozed for ${label}.`,
      );
    } catch (caught) {
      setActionError(caught.message);
    }
  }

  function openCreateForm() {
    setFormReminder(undefined);
    setFormOpen(true);
    setActionError("");
  }

  function openEditForm(reminder) {
    setFormReminder(reminder);
    setFormOpen(true);
    setActionError("");
  }

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        eyebrow="Stay on top of next steps"
        title="Reminders"
        description="Manage application follow-ups and interview preparation in one place. Reminders are shown here when due; delivery is not guaranteed."
        action={
          <button className="button-primary self-start" onClick={openCreateForm} type="button">
            <Plus aria-hidden="true" size={16} />
            New reminder
          </button>
        }
      />

      {formOpen && (
        <div className="mb-5">
          {applicationsError && (
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-400/20 bg-amber-400/[0.05] p-3 text-xs text-amber-100" role="status">
              <p>{applicationsError} You can still create a general reminder.</p>
              <button
                className="font-medium text-violet-200 hover:text-white"
                onClick={() => void loadApplications()}
                type="button"
              >
                Retry applications
              </button>
            </div>
          )}
          <ReminderForm
            applications={applications}
            onCancel={() => {
              setFormOpen(false);
              setFormReminder(undefined);
            }}
            onSubmit={submitReminder}
            reminder={formReminder}
            submitting={submitting}
          />
        </div>
      )}

      {actionError && (
        <div className="mb-4 flex items-start gap-2 rounded-xl border border-rose-400/20 bg-rose-400/[0.06] p-3 text-sm text-rose-200" role="alert">
          <AlertCircle aria-hidden="true" className="mt-0.5 shrink-0" size={16} />
          {actionError}
        </div>
      )}
      {notice && (
        <p className="mb-4 rounded-xl border border-emerald-400/20 bg-emerald-400/[0.06] px-3 py-2 text-sm text-emerald-200" role="status">
          {notice}
        </p>
      )}

      <section
        aria-label="Reminder alert preferences"
        className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/[0.07] bg-[#11111a] p-4"
      >
        <div className="min-w-0 flex-1">
          <h2 className="text-xs font-semibold text-slate-200">
            Smart alerts & sound
          </h2>
          <p className="mt-1 text-[11px] leading-5 text-slate-500">
            Sound chimes and alerts fire automatically while this app is open in a browser tab.
            {notifPermission === "denied" && " Browser notifications are blocked by site settings."}
          </p>
          {soundStatus && (
            <p className="mt-1 text-[11px] text-violet-300" role="status">
              {soundStatus}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            className="button-secondary"
            onClick={toggleSoundMute}
            type="button"
          >
            {soundMuted ? (
              <VolumeX aria-hidden="true" size={14} />
            ) : (
              <Volume2 aria-hidden="true" size={14} />
            )}
            {soundMuted ? "Unmute sound" : "Mute sound"}
          </button>
          <button
            className="button-secondary"
            onClick={() => void handleTestSound()}
            type="button"
          >
            <BellRing aria-hidden="true" size={14} />
            Test sound
          </button>
          <button
            className="button-secondary"
            onClick={() => void handleToggleBrowserNotifications()}
            type="button"
          >
            {browserNotifsOn && notifPermission === "granted" ? (
              <Bell aria-hidden="true" size={14} />
            ) : (
              <BellOff aria-hidden="true" size={14} />
            )}
            {browserNotifsOn && notifPermission === "granted"
              ? "Notifications On"
              : "Enable Notifications"}
          </button>
        </div>
      </section>

      <section
        aria-label="Reminder list controls"
        className="mb-5 flex flex-col gap-3 rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:flex-row sm:items-end"
      >
        <label className="min-w-0 flex-1 space-y-1.5 text-xs text-slate-400">
          Reminder status
          <select
            className="field-control w-full"
            onChange={(event) => {
              setState(event.target.value);
            }}
            value={state}
          >
            {REMINDER_STATES.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="min-w-0 flex-1 space-y-1.5 text-xs text-slate-400">
          Reminder type
          <select
            className="field-control w-full"
            onChange={(event) => {
              setType(event.target.value);
            }}
            value={type}
          >
            <option value="all">All types</option>
            {REMINDER_TYPES.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="min-w-0 flex-1 space-y-1.5 text-xs text-slate-400">
          Sort by date
          <select
            className="field-control w-full"
            onChange={(event) => setSort(event.target.value)}
            value={sort}
          >
            <option value="asc">Soonest first</option>
            <option value="desc">Latest first</option>
          </select>
        </label>
        <p className="pb-2 text-xs text-slate-500">{countText}</p>
      </section>

      {loading ? (
        <div aria-label="Loading reminders" className="space-y-3" role="status">
          {[0, 1, 2].map((item) => (
            <div
              className="h-28 animate-pulse rounded-2xl border border-white/[0.06] bg-white/[0.025]"
              key={item}
            />
          ))}
        </div>
      ) : error ? (
        <div className="rounded-2xl border border-rose-400/15 bg-rose-400/[0.04] p-6 text-center">
          <AlertCircle aria-hidden="true" className="mx-auto text-rose-300" size={22} />
          <p className="mt-3 text-sm text-slate-200">{error}</p>
          <button className="button-secondary mt-4" onClick={load} type="button">
            <RefreshCw aria-hidden="true" size={14} />
            Retry
          </button>
        </div>
      ) : reminders.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-white/10 bg-white/[0.015] px-5 py-12 text-center">
          <BellRing aria-hidden="true" className="mx-auto text-slate-500" size={24} />
          <h2 className="mt-3 text-sm font-semibold text-slate-200">
            {state === "all" ? "No reminders yet" : `No ${STATE_LABELS[state]?.toLowerCase()} reminders`}
          </h2>
          <p className="mx-auto mt-2 max-w-md text-xs leading-5 text-slate-500">
            {state === "all"
              ? "Create a reminder to keep track of follow-ups, interview preparation, or deadlines."
              : "Try another status or type filter, or create a reminder for a future next step."}
          </p>
          {state === "all" && (
            <button className="button-primary mt-4" onClick={openCreateForm} type="button">
              <Plus aria-hidden="true" size={15} />
              Create reminder
            </button>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          {reminders.map((reminder) => (
            <ReminderCard
              busy={busyId === reminder.id}
              highlighted={highlightedId === reminder.id}
              key={reminder.id}
              onCancel={handleCancel}
              onDelete={handleDelete}
              onComplete={(item) =>
                performAction(
                  item,
                  () => completeReminder(item.id),
                  "Reminder completed.",
                )
              }
              onEdit={openEditForm}
              onRestore={(item) =>
                performAction(
                  item,
                  () => restoreReminder(item.id),
                  "Reminder restored.",
                )
              }
              onSnooze={handleSnooze}
              reminder={reminder}
            />
          ))}
          {reminders.length < total && (
            <div className="pt-2 text-center">
              <button
                className="button-secondary"
                disabled={loadingMore}
                onClick={() => void loadMore()}
                type="button"
              >
                {loadingMore ? "Loading…" : "Load more reminders"}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
