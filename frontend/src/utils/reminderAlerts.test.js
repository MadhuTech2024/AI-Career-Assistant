import { beforeEach, describe, expect, it } from "vitest";
import {
  hasReminderNotified,
  isSoundMuted,
  markReminderNotified,
  reminderAlertKey,
  setSoundMuted,
} from "./reminderAlerts.js";

describe("reminderAlerts", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("persists sound mute state", () => {
    expect(isSoundMuted()).toBe(false);
    setSoundMuted(true);
    expect(isSoundMuted()).toBe(true);
    setSoundMuted(false);
    expect(isSoundMuted()).toBe(false);
  });

  it("deduplicates notified reminders per user and actionable timestamp", () => {
    const first = {
      notification_id: "reminder-1",
      reminder: { id: 1, actionable_at: "2026-12-27T10:00:00Z" },
    };
    const snoozed = {
      notification_id: "reminder-1",
      reminder: { id: 1, actionable_at: "2026-12-28T10:00:00Z" },
    };
    const key1 = reminderAlertKey(first);
    const keySnoozed = reminderAlertKey(snoozed);

    expect(hasReminderNotified(42, key1)).toBe(false);
    markReminderNotified(42, [key1]);
    expect(hasReminderNotified(42, key1)).toBe(true);
    expect(hasReminderNotified(99, key1)).toBe(false);
    expect(hasReminderNotified(42, keySnoozed)).toBe(false);
  });
});
