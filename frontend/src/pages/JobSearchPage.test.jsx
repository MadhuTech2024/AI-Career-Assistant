import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import JobSearchPage from "./JobSearchPage.jsx";

const { discoveryApi, jobApi, resumeApi } = vi.hoisted(() => ({
  discoveryApi: {
    getDiscoverySavedJobs: vi.fn(),
    updateDiscoverySavedJob: vi.fn(),
  },
  jobApi: {
    APPLICATION_STATUSES: ["Saved", "Applied"],
    createJob: vi.fn(),
    deleteJob: vi.fn(),
    getJobById: vi.fn(),
    matchJobToResume: vi.fn(),
    updateJobStatus: vi.fn(),
  },
  resumeApi: {
    getResumes: vi.fn(),
  },
}));

vi.mock("../services/jobDiscoveryService.js", () => discoveryApi);
vi.mock("../services/jobService.js", () => jobApi);
vi.mock("../services/resumeService.js", () => resumeApi);
vi.mock("../components/jobs/JobDiscoveryPanel.jsx", () => ({
  default: ({ onTabChange }) => (
    <button onClick={() => onTabChange("saved")} type="button">
      Saved Jobs
    </button>
  ),
}));

const job = {
  id: 29,
  title: "Software Engineer",
  company: "Example Co",
  description: "Build software.",
  location: "Remote",
  job_url: null,
  application_status: "Saved",
  created_at: "2030-03-01T00:00:00Z",
};

function renderPage() {
  return render(
    <MemoryRouter>
      <JobSearchPage />
    </MemoryRouter>,
  );
}

describe("JobSearchPage saved job metadata actions", () => {
  beforeEach(() => {
    discoveryApi.getDiscoverySavedJobs.mockResolvedValue({ jobs: [job] });
    jobApi.getJobById.mockResolvedValue({
      ...job,
      notes: "",
      application_deadline: null,
      is_archived: false,
    });
    discoveryApi.updateDiscoverySavedJob.mockResolvedValue({
      ...job,
      notes: "Follow up",
      application_deadline: null,
      is_archived: false,
    });
    resumeApi.getResumes.mockResolvedValue([]);
  });

  it("saves personal notes from the saved job details", async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Saved Jobs" }));
    await screen.findByText("Software Engineer");
    await user.click(screen.getByRole("button", { name: "View details" }));
    const details = await screen.findByRole("region", {
      name: "Personal job tracking details",
    });
    const notes = within(details).getByRole("textbox");
    await user.type(notes, "Follow up");
    await user.click(screen.getByRole("button", { name: "Save details" }));

    await waitFor(() => {
      expect(discoveryApi.updateDiscoverySavedJob).toHaveBeenCalledWith(
        29,
        expect.objectContaining({ notes: "Follow up" }),
      );
    });
  });

  it("archives the selected saved job", async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Saved Jobs" }));
    await screen.findByText("Software Engineer");
    await user.click(screen.getByRole("button", { name: "View details" }));
    const details = await screen.findByRole("region", {
      name: "Personal job tracking details",
    });
    await user.click(
      within(details).getByRole("button", { name: "Archive job" }),
    );

    await waitFor(() => {
      expect(discoveryApi.updateDiscoverySavedJob).toHaveBeenCalledWith(
        29,
        expect.objectContaining({ is_archived: true }),
      );
    });
  });
});
