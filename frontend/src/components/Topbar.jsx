import { AlertCircle, Bell, LoaderCircle, Menu, UserRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { listReminderNotifications } from "../services/reminderService.js";
import { formatDateTimeInZone } from "../utils/dateTime.js";

const pageNames = {
  "/dashboard": "Dashboard",
  "/resume-analyzer": "Resume Analyzer",
  "/cover-letters": "AI Cover Letter Generator",
  "/job-search": "Job Search",
  "/job-recommendations": "Job Recommendations",
  "/ai-agent": "AI Agent",
  "/applications": "Application Tracker",
  "/interviews": "Interview Management",
  "/reminders": "Reminders",
  "/analytics": "Career Analytics",
  "/profile": "My Profile",
};

export default function Topbar({ onMenuClick, sidebarOpen = false }) {
  const { pathname } = useLocation();
  const { user } = useAuth();
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notifications, setNotifications] = useState([]);
  const [notificationTotal, setNotificationTotal] = useState(0);
  const [notificationsLoading, setNotificationsLoading] = useState(false);
  const [notificationsError, setNotificationsError] = useState("");
  const [notificationReload, setNotificationReload] = useState(0);
  const notificationButtonRef = useRef(null);
  const initials = user?.full_name
    ?.trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();

  useEffect(() => {
    setNotificationsOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!notificationsOpen) return undefined;
    function handleEscape(event) {
      if (event.key === "Escape") {
        setNotificationsOpen(false);
        notificationButtonRef.current?.focus();
      }
    }
    window.addEventListener("keydown", handleEscape);
    return () => window.removeEventListener("keydown", handleEscape);
  }, [notificationsOpen]);

  useEffect(() => {
    const handleDueUpdated = (event) => {
      if (typeof event?.detail?.total === "number") {
        setNotificationTotal(event.detail.total);
      }
    };
    window.addEventListener("reminders:due-updated", handleDueUpdated);
    return () => window.removeEventListener("reminders:due-updated", handleDueUpdated);
  }, []);

  useEffect(() => {
    if (!notificationsOpen) return undefined;
    const controller = new AbortController();
    setNotificationsLoading(true);
    setNotificationsError("");
    listReminderNotifications({ limit: 20, signal: controller.signal })
      .then((response) => {
        setNotifications(response.notifications);
        setNotificationTotal(response.total);
      })
      .catch((error) => {
        if (error?.code !== "ERR_CANCELED") {
          setNotificationsError(
            error?.response?.status === 401
              ? "Your session expired. Sign in again to continue."
              : "Due reminders could not be loaded. Retry to check again.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setNotificationsLoading(false);
      });
    return () => controller.abort();
  }, [notificationReload, notificationsOpen]);

  return (
    <header className="sticky top-0 z-20 border-b border-white/[0.07] bg-[#0b0b12]/90 backdrop-blur-xl">
      <div className="flex h-[68px] items-center justify-between gap-4 px-4 sm:px-7 lg:px-10">
        <div className="flex min-w-0 items-center gap-3">
          <button
            id="mobile-nav-trigger"
            aria-label="Open navigation menu"
            aria-controls="workspace-navigation"
            aria-expanded={sidebarOpen}
            className="inline-flex min-h-10 min-w-10 items-center justify-center rounded-lg text-slate-400 hover:bg-white/5 md:hidden"
            onClick={onMenuClick}
            type="button"
          >
            <Menu size={19} />
          </button>
          <div>
            <p className="text-sm font-semibold text-slate-100">
              {pageNames[pathname] || "CareerPilot"}
            </p>
            <p className="hidden text-[10px] text-slate-500 sm:block">
              Workspace <span className="px-1 text-slate-700">/</span>{" "}
              {pageNames[pathname] || "Dashboard"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 sm:gap-4">
          <div className="relative">
            <button
              ref={notificationButtonRef}
              aria-controls="reminder-notification-panel"
              aria-expanded={notificationsOpen}
              aria-label={
                notificationTotal
                  ? `Due reminders, ${notificationTotal}`
                  : "Due reminders"
              }
              className="relative inline-flex min-h-10 min-w-10 items-center justify-center rounded-lg text-slate-400 transition hover:bg-white/5 hover:text-white"
              onClick={() => setNotificationsOpen((open) => !open)}
              type="button"
            >
              <Bell size={17} strokeWidth={1.8} />
              {notificationTotal > 0 && (
                <span
                  aria-hidden="true"
                  className="absolute -right-1 -top-1 flex min-w-4 items-center justify-center rounded-full bg-violet-500 px-1 text-[9px] font-semibold leading-4 text-white"
                >
                  {notificationTotal > 99 ? "99+" : notificationTotal}
                </span>
              )}
            </button>
            {notificationsOpen && (
              <section
                aria-label="Due reminder notifications"
                className="absolute right-0 top-12 z-30 w-[min(90vw,360px)] rounded-2xl border border-white/10 bg-[#15151f] p-4 shadow-2xl shadow-black/40"
                id="reminder-notification-panel"
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-slate-100">
                      Due reminders
                    </h2>
                    <p className="mt-1 text-[10px] text-slate-500">
                      In-app reminder feed · no delivery or read status
                    </p>
                  </div>
                  <span className="rounded-full bg-violet-400/10 px-2 py-1 text-[10px] text-violet-200">
                    {notificationTotal}
                  </span>
                </div>
                {notificationsLoading ? (
                  <p className="flex items-center justify-center gap-2 py-7 text-xs text-slate-400" role="status">
                    <LoaderCircle aria-hidden="true" className="animate-spin" size={14} />
                    Checking reminders…
                  </p>
                ) : notificationsError ? (
                  <div className="py-5 text-center" role="alert">
                    <AlertCircle aria-hidden="true" className="mx-auto text-rose-300" size={17} />
                    <p className="mt-2 text-xs text-rose-200">{notificationsError}</p>
                    <button
                      className="mt-3 text-xs text-violet-300 hover:text-violet-200"
                      onClick={() => setNotificationReload((current) => current + 1)}
                      type="button"
                    >
                      Retry
                    </button>
                  </div>
                ) : notifications.length ? (
                  <ul className="mt-3 max-h-72 divide-y divide-white/[0.06] overflow-y-auto">
                    {notifications.map(({ notification_id, message, reminder }) => (
                      <li key={notification_id}>
                        <Link
                          className="block rounded-lg px-2 py-3 hover:bg-white/[0.04]"
                          onClick={() => setNotificationsOpen(false)}
                          to={`/reminders?reminder_id=${reminder.id}`}
                        >
                          <span className="block break-words text-xs font-medium text-slate-200">
                            {message}
                          </span>
                          <span className="mt-1 block text-[10px] text-slate-500">
                            {formatDateTimeInZone(
                              reminder.actionable_at,
                              reminder.timezone,
                            )}{" "}
                            · {reminder.timezone}
                          </span>
                          {reminder.application && (
                            <span className="mt-1 block truncate text-[10px] text-violet-300">
                              {reminder.application.job_title} ·{" "}
                              {reminder.application.company}
                            </span>
                          )}
                        </Link>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="py-7 text-center text-xs text-slate-500">
                    No due reminders right now.
                  </p>
                )}
                <Link
                  className="mt-2 inline-flex min-h-9 items-center text-xs font-medium text-violet-300 hover:text-violet-200"
                  onClick={() => setNotificationsOpen(false)}
                  to="/reminders"
                >
                  Manage reminders
                </Link>
              </section>
            )}
          </div>
          <Link
            aria-label={`View profile${user?.full_name ? ` for ${user.full_name}` : ""}`}
            className="flex min-h-10 min-w-10 items-center gap-2 rounded-lg px-1.5 py-1 hover:bg-white/[0.04]"
            to="/profile"
          >
            <span
              aria-hidden="true"
              className="flex size-7 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-fuchsia-400 to-violet-600 text-[9px] font-bold text-white"
            >
              {initials || <UserRound aria-hidden="true" size={13} />}
            </span>
            <span className="hidden max-w-36 truncate text-xs font-medium text-slate-300 sm:block">
              {user?.full_name}
            </span>
          </Link>
        </div>
      </div>
    </header>
  );
}
