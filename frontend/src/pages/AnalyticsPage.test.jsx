import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AnalyticsPage from "./AnalyticsPage.jsx";

const { getAnalyticsSummary } = vi.hoisted(() => ({
  getAnalyticsSummary: vi.fn(),
}));

vi.mock("../services/analyticsService.js", () => ({ getAnalyticsSummary }));

function analyticsSummary() {
  const conversion = { numerator: 2, denominator: 4, rate_percent: 50 };
  return {
    applications: {
      total_active_applications: 4,
      total_saved_jobs: 2,
      total_applied: 3,
      applications_submitted_in_period: 2,
      status_distribution: { Applied: 2, Interview: 1, Offered: 1 },
      conversions: {
        saved_to_applied: conversion,
        applied_to_interview: conversion,
        interview_to_offer: conversion,
        application_to_offer: conversion,
        rejection_rate: conversion,
      },
    },
    interviews: {
      upcoming_interviews: 1,
      completed_interviews: 2,
    },
    reminders: {
      pending_followups: 3,
      overdue_reminders: 1,
    },
    trends: {
      timezone: "UTC",
      monthly: [
        {
          month: "2030-03",
          applications_created: 2,
          applications_submitted: 1,
          interviews_scheduled: 1,
          offers_received: 0,
        },
      ],
    },
  };
}

describe("AnalyticsPage", () => {
  beforeEach(() => {
    getAnalyticsSummary.mockResolvedValue(analyticsSummary());
  });

  it("loads real metrics and requests the selected reporting period", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <AnalyticsPage />
      </MemoryRouter>,
    );

    expect(screen.getByRole("status", { name: "Loading analytics" })).toBeTruthy();
    expect(await screen.findByText("Active applications")).toBeTruthy();
    expect(screen.getByText("Upcoming interviews")).toBeTruthy();
    expect(screen.getByText("Monthly activity")).toBeTruthy();
    expect(screen.getByText("Applied → interview")).toBeTruthy();

    await user.selectOptions(
      screen.getByLabelText("Reporting period"),
      "6m",
    );
    await waitFor(() =>
      expect(getAnalyticsSummary).toHaveBeenLastCalledWith(
        expect.objectContaining({ period: "6m", timezone: expect.any(String) }),
      ),
    );
  });

  it("shows an error and retries the analytics request", async () => {
    const user = userEvent.setup();
    getAnalyticsSummary
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce(analyticsSummary());
    render(
      <MemoryRouter>
        <AnalyticsPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Could not reach the server/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Monthly activity")).toBeTruthy();
  });
});
