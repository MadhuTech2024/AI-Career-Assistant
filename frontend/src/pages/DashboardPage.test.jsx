import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import DashboardPage from "./DashboardPage.jsx";

const { getDashboardSummary } = vi.hoisted(() => ({
  getDashboardSummary: vi.fn(),
}));

vi.mock("../services/dashboardService.js", () => ({ getDashboardSummary }));
vi.mock("../context/AuthContext.jsx", () => ({
  useAuth: () => ({ user: { id: 2, full_name: "Career User" } }),
}));

function emptySummary() {
  return {
    resume_count: 0,
    job_count: 0,
    application_count: 0,
    interview_count: 0,
    offer_count: 0,
    recent_activities: [],
    application_status_summary: {},
    latest_resume: null,
    primary_resume: null,
    recommendations_preview: [],
    upcoming_interviews: [],
    overdue_reminders: [],
  };
}

function renderPage() {
  return render(
    <MemoryRouter>
      <DashboardPage />
    </MemoryRouter>,
  );
}

describe("DashboardPage", () => {
  beforeEach(() => {
    getDashboardSummary.mockResolvedValue(emptySummary());
  });

  it("shows backend zero values and working quick-action navigation", async () => {
    renderPage();
    expect(await screen.findByText("No recent activity yet. Upload a resume or save a job to get started.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Upload Resume" }).getAttribute("href")).toBe(
      "/resume-analyzer",
    );
    expect(screen.getByRole("link", { name: "Generate Cover Letter" }).getAttribute("href")).toBe(
      "/cover-letters",
    );
    expect(screen.getByText("No upcoming interviews. Schedule one from your application tracker.")).toBeTruthy();
    expect(screen.getByText("No overdue reminders. Your follow-ups are up to date.")).toBeTruthy();
  });

  it("renders nonzero dashboard statistics and persisted previews", async () => {
    getDashboardSummary.mockResolvedValue({
      ...emptySummary(),
      resume_count: 2,
      job_count: 4,
      application_count: 3,
      interview_count: 1,
      offer_count: 1,
      recent_activities: [
        {
          activity_type: "application_activity",
          title: "Interview scheduled",
          description: "Technical interview · Engineer at Example Co",
          related_id: 9,
          application_id: 6,
          event_type: "interview_scheduled",
          activity_id: 20,
          occurred_at: "2030-03-10T09:00:00Z",
        },
      ],
      upcoming_interviews: [
        {
          id: 11,
          application_id: 6,
          title: "Technical interview",
          interview_type: "technical",
          scheduled_start: "2030-03-12T10:00:00Z",
          scheduled_end: "2030-03-12T11:00:00Z",
          timezone: "UTC",
          status: "scheduled",
          job_title: "Engineer",
          company: "Example Co",
          meeting_url: null,
          location: null,
        },
      ],
      overdue_reminders: [
        {
          id: 14,
          application_id: 6,
          title: "Follow up",
          reminder_type: "application_follow_up",
          remind_at: "2020-03-10T09:00:00Z",
          snoozed_until: null,
          timezone: "UTC",
          job_title: "Engineer",
          company: "Example Co",
        },
      ],
    });
    renderPage();

    const statistics = await screen.findByRole("region", {
      name: "Career statistics",
    });
    expect(within(statistics).getByText("2")).toBeTruthy();
    expect(within(statistics).getByText("4")).toBeTruthy();
    expect(screen.getByText("Interview scheduled")).toBeTruthy();
    expect(screen.getByText("Technical interview")).toBeTruthy();
    expect(screen.getByText("Follow up")).toBeTruthy();
  });

  it("shows an error and retries loading the dashboard", async () => {
    const user = userEvent.setup();
    getDashboardSummary
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce(emptySummary());
    renderPage();

    expect(await screen.findByText("Your dashboard could not be loaded. Check your connection and retry.")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No overdue reminders. Your follow-ups are up to date.")).toBeTruthy();
  });
});
