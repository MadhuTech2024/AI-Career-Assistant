import { BellRing, Volume2, VolumeX, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { listReminderNotifications } from "../services/reminderService.js";
import {
  hasReminderNotified,
  isSoundMuted,
  markReminderNotified,
  playReminderChime,
  reminderAlertKey,
  setSoundMuted,
  showBrowserNotification,
  unlockReminderAudio,
} from "../utils/reminderAlerts.js";

const POLL_INTERVAL_MS = 30_000;

export default function ReminderAlertMonitor() {
  const { user, isAuthenticated } = useAuth();
  const [activeAlert, setActiveAlert] = useState(null);
  const [muted, setMuted] = useState(() => isSoundMuted());

  useEffect(() => {
    const handleUnlock = () => {
      void unlockReminderAudio();
    };
    window.addEventListener("pointerdown", handleUnlock, { once: true });
    window.addEventListener("keydown", handleUnlock, { once: true });
    return () => {
      window.removeEventListener("pointerdown", handleUnlock);
      window.removeEventListener("keydown", handleUnlock);
    };
  }, []);

  useEffect(() => {
    if (!isAuthenticated || !user?.id) return undefined;
    let active = true;
    let currentController = null;

    async function checkDueReminders() {
      currentController?.abort();
      const controller = new AbortController();
      currentController = controller;
      try {
        const data = await listReminderNotifications({
          limit: 20,
          signal: controller.signal,
        });
        if (!active || controller.signal.aborted) return;
        window.dispatchEvent(
          new CustomEvent("reminders:due-updated", {
            detail: { total: data.total },
          }),
        );
        const fresh = data.notifications.filter((item) => {
          const key = reminderAlertKey(item);
          return key && !hasReminderNotified(user.id, key);
        });
        if (fresh.length === 0) return;

        markReminderNotified(
          user.id,
          fresh.map((item) => reminderAlertKey(item)),
        );
        setActiveAlert({
          count: fresh.length,
          first: fresh[0],
        });
        if (!isSoundMuted()) {
          void playReminderChime();
        }
        for (const notification of fresh.slice(0, 3)) {
          showBrowserNotification(notification);
        }
      } catch {
        // Polling failures are silent to avoid interrupting active workflows.
      }
    }

    void checkDueReminders();
    const intervalId = window.setInterval(() => {
      if (document.visibilityState !== "hidden") {
        void checkDueReminders();
      }
    }, POLL_INTERVAL_MS);

    const handleMuteSync = (event) => {
      if (typeof event?.detail?.muted === "boolean") {
        setMuted(event.detail.muted);
      }
    };
    window.addEventListener("reminders:mute-changed", handleMuteSync);

    return () => {
      active = false;
      currentController?.abort();
      window.clearInterval(intervalId);
      window.removeEventListener("reminders:mute-changed", handleMuteSync);
    };
  }, [isAuthenticated, user?.id]);

  function toggleMute() {
    const next = !muted;
    setMuted(next);
    setSoundMuted(next);
    window.dispatchEvent(
      new CustomEvent("reminders:mute-changed", { detail: { muted: next } }),
    );
  }

  if (!activeAlert) return null;

  return (
    <div
      aria-live="assertive"
      className="fixed bottom-4 right-4 z-50 w-[min(92vw,360px)] rounded-2xl border border-violet-400/30 bg-[#151522] p-4 shadow-2xl shadow-black/50"
      role="alert"
    >
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-xl bg-violet-500/20 text-violet-200">
          <BellRing aria-hidden="true" size={17} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold text-white">
            {activeAlert.count === 1
              ? "Reminder due now"
              : `${activeAlert.count} reminders due now`}
          </p>
          <p className="mt-1 break-words text-[11px] text-slate-300">
            {activeAlert.first?.reminder?.title || activeAlert.first?.message}
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Link
              className="rounded-lg bg-violet-500 px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-violet-400"
              onClick={() => setActiveAlert(null)}
              to={`/reminders?reminder_id=${activeAlert.first?.reminder?.id || ""}`}
            >
              View reminder
            </Link>
            <button
              aria-label={muted ? "Unmute reminder sound" : "Mute reminder sound"}
              className="inline-flex items-center gap-1 rounded-lg border border-white/[0.1] px-2 py-1.5 text-[10px] text-slate-300 hover:bg-white/[0.05]"
              onClick={toggleMute}
              type="button"
            >
              {muted ? <VolumeX size={12} /> : <Volume2 size={12} />}
              {muted ? "Muted" : "Mute"}
            </button>
          </div>
        </div>
        <button
          aria-label="Dismiss reminder alert"
          className="rounded-lg p-1 text-slate-500 hover:bg-white/[0.05] hover:text-white"
          onClick={() => setActiveAlert(null)}
          type="button"
        >
          <X size={15} />
        </button>
      </div>
    </div>
  );
}
