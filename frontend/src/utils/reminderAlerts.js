const MUTE_KEY = "aca:reminder-sound-muted";
const BROWSER_NOTIF_KEY = "aca:reminder-browser-notifications";
const FIRED_PREFIX = "aca:reminder-fired:";
const MAX_FIRED_KEYS = 200;

let sharedAudioContext = null;

function safeStorageGet(key) {
  try {
    return typeof window !== "undefined" ? window.localStorage.getItem(key) : null;
  } catch {
    return null;
  }
}

function safeStorageSet(key, value) {
  try {
    if (typeof window !== "undefined") {
      window.localStorage.setItem(key, value);
    }
  } catch {
    // Storage may be unavailable in private browsing or restricted contexts.
  }
}

export function isSoundMuted() {
  return safeStorageGet(MUTE_KEY) === "true";
}

export function setSoundMuted(muted) {
  safeStorageSet(MUTE_KEY, muted ? "true" : "false");
}

export function isBrowserNotificationsEnabled() {
  return safeStorageGet(BROWSER_NOTIF_KEY) === "true";
}

export function setBrowserNotificationsEnabled(enabled) {
  safeStorageSet(BROWSER_NOTIF_KEY, enabled ? "true" : "false");
}

export function getNotificationPermission() {
  if (typeof window === "undefined" || typeof Notification === "undefined") {
    return "unsupported";
  }
  return Notification.permission;
}

export async function requestBrowserNotificationPermission() {
  if (typeof window === "undefined" || typeof Notification === "undefined") {
    return "unsupported";
  }
  try {
    const result = await Notification.requestPermission();
    if (result === "granted") {
      setBrowserNotificationsEnabled(true);
    }
    return result;
  } catch {
    return Notification.permission || "denied";
  }
}

function getAudioContext() {
  if (typeof window === "undefined") return null;
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return null;
  if (!sharedAudioContext) {
    sharedAudioContext = new AudioCtx();
  }
  return sharedAudioContext;
}

export async function unlockReminderAudio() {
  const ctx = getAudioContext();
  if (!ctx) return false;
  if (ctx.state === "suspended") {
    try {
      await ctx.resume();
    } catch {
      return false;
    }
  }
  return ctx.state === "running";
}

export async function playReminderChime({ force = false } = {}) {
  if (!force && isSoundMuted()) {
    return { played: false, reason: "muted" };
  }
  const ctx = getAudioContext();
  if (!ctx) {
    return { played: false, reason: "unsupported" };
  }
  try {
    if (ctx.state === "suspended") {
      await ctx.resume();
    }
    if (ctx.state !== "running") {
      return { played: false, reason: "interaction_required" };
    }

    const now = ctx.currentTime;
    const notes = [
      { freq: 587.33, start: 0.0, duration: 0.14 }, // D5
      { freq: 880.0, start: 0.16, duration: 0.24 }, // A5
    ];
    for (const note of notes) {
      const oscillator = ctx.createOscillator();
      const gain = ctx.createGain();
      oscillator.type = "sine";
      oscillator.frequency.setValueAtTime(note.freq, now + note.start);
      gain.gain.setValueAtTime(0.001, now + note.start);
      gain.gain.exponentialRampToValueAtTime(0.14, now + note.start + 0.02);
      gain.gain.exponentialRampToValueAtTime(
        0.001,
        now + note.start + note.duration,
      );
      oscillator.connect(gain);
      gain.connect(ctx.destination);
      oscillator.start(now + note.start);
      oscillator.stop(now + note.start + note.duration + 0.02);
    }
    return { played: true };
  } catch {
    return { played: false, reason: "playback_failed" };
  }
}

export function reminderAlertKey(notification) {
  const reminder = notification?.reminder;
  if (!reminder?.id) return notification?.notification_id || "";
  return `${reminder.id}:${reminder.actionable_at || reminder.remind_at || ""}`;
}

function readFiredKeys(userId) {
  if (!userId) return [];
  const raw = safeStorageGet(`${FIRED_PREFIX}${userId}`);
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((item) => typeof item === "string") : [];
  } catch {
    return [];
  }
}

export function hasReminderNotified(userId, alertKey) {
  if (!userId || !alertKey) return false;
  return readFiredKeys(userId).includes(alertKey);
}

export function markReminderNotified(userId, alertKeys) {
  if (!userId || !alertKeys?.length) return;
  const existing = readFiredKeys(userId);
  const merged = [...existing];
  for (const key of alertKeys) {
    if (key && !merged.includes(key)) {
      merged.push(key);
    }
  }
  const trimmed = merged.slice(-MAX_FIRED_KEYS);
  safeStorageSet(`${FIRED_PREFIX}${userId}`, JSON.stringify(trimmed));
}

export function showBrowserNotification(notification) {
  if (
    !isBrowserNotificationsEnabled() ||
    getNotificationPermission() !== "granted"
  ) {
    return false;
  }
  const reminder = notification?.reminder;
  if (!reminder) return false;
  try {
    const bodyParts = [];
    if (reminder.application?.job_title) {
      bodyParts.push(
        `${reminder.application.job_title}${reminder.application.company ? ` at ${reminder.application.company}` : ""}`,
      );
    }
    if (reminder.description) {
      bodyParts.push(reminder.description.slice(0, 120));
    }
    const instance = new Notification(notification.message || `Reminder due: ${reminder.title}`, {
      body: bodyParts.join(" · ") || "Open AI Career Assistant to review.",
      tag: `aca-reminder-${reminder.id}`,
      renotify: false,
    });
    instance.onclick = () => {
      window.focus();
      window.location.assign(`/reminders?reminder_id=${reminder.id}`);
      instance.close();
    };
    return true;
  } catch {
    return false;
  }
}
