import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import RemindersPage from "./RemindersPage.jsx";

const reminderApi = vi.hoisted(() => ({
  cancelReminder: vi.fn(),
  completeReminder: vi.fn(),
  createReminder: vi.fn(),
  listReminders: vi.fn(),
  restoreReminder: vi.fn(),
  snoozeReminder: vi.fn(),
  updateReminder: vi.fn(),
}));
const jobApi = vi.hoisted(() => ({ getApplications: vi.fn() }));

vi.mock("../services/reminderService.js", () => ({
  ...reminderApi,
  REMINDER_STATES: [
    ["all", "All reminders"],
    ["upcoming", "Upcoming"],
    ["due", "Due now"],
    ["overdue", "Overdue"],
    ["snoozed", "Snoozed"],
    ["completed", "Completed"],
    ["cancelled", "Cancelled"],
  ],
  REMINDER_TYPES: [["custom", "Custom"]],
}));
vi.mock("../services/jobService.js", () => jobApi);

function reminder(overrides = {}) {
  return {
    id: 8,
    application_id: null,
    title: "Follow up with recruiter",
    description: "Ask about the next steps.",
    reminder_type: "custom",
    remind_at: "2030-03-10T09:00:00Z",
    timezone: "UTC",
    status: "pending",
    completed_at: null,
    snoozed_until: null,
    created_at: "2030-03-01T10:00:00Z",
    updated_at: "2030-03-01T10:00:00Z",
    application: null,
    actionable_at: "2030-03-10T09:00:00Z",
    state: "overdue",
    ...overrides,
  };
}

function renderPage(path = "/reminders") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <RemindersPage />
    </MemoryRouter>,
  );
}

describe("RemindersPage", () => {
  beforeEach(() => {
    jobApi.getApplications.mockResolvedValue({ applications: [] });
    reminderApi.listReminders.mockResolvedValue({
      reminders: [],
      total: 0,
    });
    reminderApi.createReminder.mockResolvedValue(reminder());
    reminderApi.completeReminder.mockResolvedValue(
      reminder({ status: "completed", state: "completed" }),
    );
  });

  it("shows loading, empty, and a query-selected reminder state", async () => {
    let finishRequest;
    reminderApi.listReminders.mockReturnValueOnce(
      new Promise((resolve) => {
        finishRequest = resolve;
      }),
    );
    renderPage("/reminders?state=overdue");

    expect(screen.getByRole("status", { name: "Loading reminders" })).toBeTruthy();
    finishRequest({ reminders: [], total: 0 });

    expect(await screen.findByText("No overdue reminders")).toBeTruthy();
    expect(reminderApi.listReminders).toHaveBeenCalledWith(
      expect.objectContaining({ state: "overdue", offset: 0 }),
    );
  });

  it("creates a timezone-aware reminder without duplicate submits", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("No reminders yet");
    await user.click(screen.getByRole("button", { name: "New reminder" }));
    await user.type(screen.getByLabelText("Title"), "Send a follow-up");
    fireEvent.change(screen.getByLabelText("Timezone"), {
      target: { value: "UTC" },
    });
    fireEvent.change(screen.getByLabelText("Reminder date and time"), {
      target: { value: "2030-03-10T09:00" },
    });

    const form = screen.getByRole("form", { name: "Create reminder" });
    const submit = within(form).getByRole("button", {
      name: "Create reminder",
    });
    await user.dblClick(submit);
    await waitFor(() => expect(reminderApi.createReminder).toHaveBeenCalledOnce());
    expect(reminderApi.createReminder).toHaveBeenCalledWith(
      expect.objectContaining({
        title: "Send a follow-up",
        timezone: "UTC",
        remind_at: "2030-03-10T09:00:00+00:00",
      }),
    );
    expect(await screen.findByRole("status")).toBeTruthy();
    expect(screen.getByText("Reminder created.")).toBeTruthy();
  });

  it("surfaces API errors and retries the reminder list", async () => {
    const user = userEvent.setup();
    reminderApi.listReminders
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce({ reminders: [], total: 0 });
    renderPage();

    expect(await screen.findByText(/Could not reach the server/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No reminders yet")).toBeTruthy();
    expect(reminderApi.listReminders).toHaveBeenCalledTimes(2);
  });

  it("completes a pending reminder and refreshes the list", async () => {
    const user = userEvent.setup();
    reminderApi.listReminders
      .mockResolvedValueOnce({ reminders: [reminder()], total: 1 })
      .mockResolvedValueOnce({
        reminders: [
          reminder({ status: "completed", state: "completed" }),
        ],
        total: 1,
      });
    renderPage();

    await user.click(
      await screen.findByRole("button", { name: "Complete" }),
    );
    expect(reminderApi.completeReminder).toHaveBeenCalledWith(8);
    expect(await screen.findByText("Reminder completed.")).toBeTruthy();
  });
});
