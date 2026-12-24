import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ApplicationsPage from "./ApplicationsPage.jsx";

const jobApi = vi.hoisted(() => ({
  deleteApplication: vi.fn(),
  getApplications: vi.fn(),
  updateJobStatus: vi.fn(),
}));
const interviewApi = vi.hoisted(() => ({ listInterviews: vi.fn() }));
const activityApi = vi.hoisted(() => ({
  getApplicationActivity: vi.fn(),
}));

vi.mock("../services/jobService.js", () => ({
  ...jobApi,
  APPLICATION_STATUSES: ["Saved", "Applied", "Interview", "Offered"],
}));
vi.mock("../services/interviewService.js", () => interviewApi);
vi.mock("../services/activityService.js", () => activityApi);

const application = {
  id: 17,
  job_id: 29,
  status: "Applied",
  created_at: "2030-03-01T00:00:00Z",
  job: {
    id: 29,
    title: "Software Engineer",
    company: "Example Co",
    location: "Remote",
  },
};

describe("ApplicationsPage activity timeline", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  beforeEach(() => {
    jobApi.getApplications.mockResolvedValue({ applications: [application] });
    interviewApi.listInterviews.mockResolvedValue({ interviews: [], total: 0 });
    jobApi.deleteApplication.mockResolvedValue({ message: "deleted" });
    activityApi.getApplicationActivity.mockResolvedValue({
      activities: [
        {
          id: 1,
          title: "Application status changed",
          description: "Application status changed from Saved to Applied.",
          timestamp: "2030-03-01T10:00:00Z",
          event_type: "status_changed",
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    });
  });

  it("opens a linked application's real activity and filters event types", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/applications?application_id=17"]}>
        <ApplicationsPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText("Application status changed")).toBeTruthy();
    expect(activityApi.getApplicationActivity).toHaveBeenCalledWith(
      17,
      expect.objectContaining({ limit: 20, offset: 0 }),
    );
    await user.selectOptions(
      screen.getByLabelText("Filter events"),
      "status_changed",
    );
    await waitFor(() =>
      expect(activityApi.getApplicationActivity).toHaveBeenLastCalledWith(
        17,
        expect.objectContaining({
          event_type: "status_changed",
          limit: 20,
          offset: 0,
        }),
      ),
    );
  });

  it("removes only the tracker entry and explains the saved listing is retained", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(
      <MemoryRouter>
        <ApplicationsPage />
      </MemoryRouter>,
    );

    await user.click(
      await screen.findByRole("button", {
        name: "Remove tracker for Software Engineer",
      }),
    );

    expect(jobApi.deleteApplication).toHaveBeenCalledWith(17);
    expect(
      await screen.findByText(/saved job remains available in Job Search/i),
    ).toBeTruthy();
    expect(screen.getByText("No saved jobs in your tracker yet.")).toBeTruthy();
  });
});
