import api from "../lib/api.js";

export const REMINDER_TYPES = [
  ["recruiter_follow_up", "Recruiter follow-up"],
  ["application_follow_up", "Application follow-up"],
  ["interview_preparation", "Interview preparation"],
  ["interview_reminder", "Interview reminder"],
  ["application_deadline", "Application deadline"],
  ["custom", "Custom"],
];

export const REMINDER_STATES = [
  ["all", "All reminders"],
  ["upcoming", "Upcoming"],
  ["due", "Due now"],
  ["overdue", "Overdue"],
  ["snoozed", "Snoozed"],
  ["completed", "Completed"],
  ["cancelled", "Cancelled"],
];

export async function listReminders({
  state = "all",
  reminder_type,
  application_id,
  sort = "asc",
  limit = 50,
  offset = 0,
  signal,
} = {}) {
  const { data } = await api.get("/reminders/", {
    params: { state, reminder_type, application_id, sort, limit, offset },
    signal,
  });
  if (!Array.isArray(data?.reminders) || !Number.isInteger(data?.total)) {
    throw new Error("Unexpected reminder list response.");
  }
  return data;
}

export async function createReminder(payload, { signal } = {}) {
  const { data } = await api.post("/reminders/", payload, { signal });
  return data;
}

export async function updateReminder(reminderId, payload, { signal } = {}) {
  const { data } = await api.patch(`/reminders/${reminderId}`, payload, {
    signal,
  });
  return data;
}

export async function completeReminder(reminderId, { signal } = {}) {
  const { data } = await api.post(
    `/reminders/${reminderId}/complete`,
    {},
    { signal },
  );
  return data;
}

export async function snoozeReminder(
  reminderId,
  snoozedUntil,
  { signal } = {},
) {
  const { data } = await api.post(
    `/reminders/${reminderId}/snooze`,
    { snoozed_until: snoozedUntil },
    { signal },
  );
  return data;
}

export async function restoreReminder(reminderId, { signal } = {}) {
  const { data } = await api.post(
    `/reminders/${reminderId}/restore`,
    {},
    { signal },
  );
  return data;
}

export async function cancelReminder(reminderId, { signal } = {}) {
  const { data } = await api.post(
    `/reminders/${reminderId}/cancel`,
    {},
    { signal },
  );
  return data;
}

export async function deleteReminder(reminderId, { signal } = {}) {
  await api.delete(`/reminders/${reminderId}`, { signal });
}

export async function listReminderNotifications({ limit = 20, signal } = {}) {
  const { data } = await api.get("/reminders/notifications", {
    params: { limit },
    signal,
  });
  if (!Array.isArray(data?.notifications) || data.delivered !== false) {
    throw new Error("Unexpected reminder notification response.");
  }
  return data;
}
