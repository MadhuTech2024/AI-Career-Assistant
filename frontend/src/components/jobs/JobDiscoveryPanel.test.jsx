import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import JobDiscoveryPanel from "./JobDiscoveryPanel.jsx";

const resumeApi = vi.hoisted(() => ({
  getResumeAnalyses: vi.fn(),
  getResumes: vi.fn(),
}));
const discoveryApi = vi.hoisted(() => ({
  getJobDiscoveryProviders: vi.fn(),
  saveDiscoveredJob: vi.fn(),
  searchDiscoveredJobs: vi.fn(),
}));

vi.mock("../../services/resumeService.js", () => resumeApi);
vi.mock("../../services/jobDiscoveryService.js", () => discoveryApi);

describe("JobDiscoveryPanel resume matching", () => {
  beforeEach(() => {
    resumeApi.getResumes.mockResolvedValue([
      { id: 12, file_name: "primary.pdf", is_primary: true },
    ]);
    resumeApi.getResumeAnalyses.mockResolvedValue([
      {
        resume_id: 12,
        analysis: {
          technical_skills: ["Python", "FastAPI"],
          suggested_job_roles: ["Backend Engineer"],
        },
      },
    ]);
    discoveryApi.getJobDiscoveryProviders.mockResolvedValue({ providers: [] });
    discoveryApi.searchDiscoveredJobs.mockResolvedValue({
      jobs: [],
      total: 0,
      page: 1,
      page_size: 20,
      fetched_at: "2030-01-01T00:00:00Z",
      providers: [],
      external_searches: [],
    });
  });

  it("uses a resume's suggested role and selected resume for matching", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <JobDiscoveryPanel activeTab="discover" onTabChange={() => {}} />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Match scores use Python, FastAPI/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Search jobs" }));

    expect(await screen.findByText(/0 public API listings/)).toBeTruthy();
    expect(discoveryApi.searchDiscoveredJobs).toHaveBeenCalledWith(
      expect.objectContaining({
        keywords: "Backend Engineer",
        resume_id: 12,
      }),
    );
  });

  it("prioritizes explicit remote Product Designer query over resume suggested role and reports source errors", async () => {
    const user = userEvent.setup();
    discoveryApi.searchDiscoveredJobs.mockResolvedValue({
      jobs: [],
      total: 0,
      page: 1,
      page_size: 20,
      fetched_at: "2030-01-01T00:00:00Z",
      providers: [
        {
          provider: "himalayas",
          display_name: "Himalayas",
          integration_type: "public_api",
          status: "error",
          supports_live_results: false,
        },
      ],
      external_searches: [],
    });

    render(
      <MemoryRouter>
        <JobDiscoveryPanel activeTab="discover" onTabChange={() => {}} />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Match scores use Python, FastAPI/)).toBeTruthy();
    await user.type(screen.getByLabelText("Job title or keywords"), "Product Designer");
    await user.click(screen.getByLabelText("Remote"));
    await user.click(screen.getByRole("button", { name: "Search jobs" }));

    expect(discoveryApi.searchDiscoveredJobs).toHaveBeenCalledWith(
      expect.objectContaining({
        keywords: "Product Designer",
        work_modes: ["remote"],
        resume_id: 12,
      }),
    );
    expect(
      await screen.findByText(/One or more public job sources could not be reached right now/),
    ).toBeTruthy();
  });
});
