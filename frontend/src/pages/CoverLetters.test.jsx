import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import CoverLettersPage from "./CoverLetters.jsx";

const { api } = vi.hoisted(() => ({
  api: {
    get: vi.fn(),
    post: vi.fn(),
  },
}));

vi.mock("../lib/api.js", () => ({ default: api }));

function renderPage() {
  return render(
    <MemoryRouter>
      <CoverLettersPage />
    </MemoryRouter>,
  );
}

describe("CoverLettersPage generation retry", () => {
  beforeEach(() => {
    api.get.mockImplementation(async (path) => {
      if (path === "/resumes/") {
        return {
          data: {
            resumes: [
              {
                id: 4,
                file_name: "resume.pdf",
                uploaded_at: "2030-01-01T00:00:00Z",
                is_primary: true,
              },
            ],
          },
        };
      }
      if (path === "/jobs/") {
        return {
          data: {
            jobs: [
              {
                id: 8,
                title: "Backend Engineer",
                company: "Example Labs",
                location: "Remote",
              },
            ],
          },
        };
      }
      return { data: { connected: false } };
    });
  });

  it("shows a provider timeout and retries with the same resume and job", async () => {
    const user = userEvent.setup();
    api.post
      .mockRejectedValueOnce({ response: { status: 504 } })
      .mockResolvedValueOnce({
        data: {
          cover_letter: "Personalized cover letter content",
          job_title: "Backend Engineer",
          company: "Example Labs",
        },
      });

    renderPage();

    const resumeSelect = await screen.findByLabelText("Resume");
    const jobSelect = screen.getByLabelText("Saved job");
    expect(resumeSelect.value).toBe("4");
    await user.selectOptions(jobSelect, "8");
    await user.click(screen.getByRole("button", { name: "Generate Cover Letter" }));

    expect(
      await screen.findByText("Gemini took too long to respond. Please retry."),
    ).toBeTruthy();
    expect(resumeSelect.value).toBe("4");
    expect(jobSelect.value).toBe("8");

    await user.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => {
      expect(api.post).toHaveBeenCalledTimes(2);
    });
    expect(api.post).toHaveBeenNthCalledWith(
      1,
      "/cover-letters/generate",
      { resume_id: 4, job_id: 8 },
      { timeout: 65_000 },
    );
    expect(api.post).toHaveBeenNthCalledWith(
      2,
      "/cover-letters/generate",
      { resume_id: 4, job_id: 8 },
      { timeout: 65_000 },
    );
    expect(await screen.findByText("Personalized cover letter content")).toBeTruthy();
  });

  it.each([
    [503, "Gemini is temporarily unavailable."],
    [429, "Gemini request quota or rate limit reached."],
  ])("shows the specific provider message for HTTP %s", async (status, message) => {
    const user = userEvent.setup();
    api.post.mockRejectedValueOnce({ response: { status } });

    renderPage();
    await screen.findByLabelText("Resume");
    await user.selectOptions(screen.getByLabelText("Saved job"), "8");
    await user.click(screen.getByRole("button", { name: "Generate Cover Letter" }));

    expect(await screen.findByText(message)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
  });

  it("explains a network failure and offers retry", async () => {
    const user = userEvent.setup();
    api.post.mockRejectedValueOnce({ request: {} });

    renderPage();
    await screen.findByLabelText("Resume");
    await user.selectOptions(screen.getByLabelText("Saved job"), "8");
    await user.click(screen.getByRole("button", { name: "Generate Cover Letter" }));

    expect(await screen.findByText("Check your backend connection.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
  });

  it("does not crash when resumes or jobs API returns undefined/HTML payloads", async () => {
    api.get.mockImplementation(async (path) => {
      if (path === "/resumes/") return { data: "<html>502 Bad Gateway</html>" };
      if (path === "/jobs/") return { data: {} };
      return { data: { connected: false } };
    });

    renderPage();

    expect(
      await screen.findByText(
        "Received an unexpected response while loading resumes. Please retry.",
      ),
    ).toBeTruthy();
    expect(
      await screen.findByText(
        "Received an unexpected response while loading saved jobs. Please retry.",
      ),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Retry loading resumes" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Retry loading jobs" })).toBeTruthy();
  });

  it("generates an editable cover letter while Gmail is disconnected and keeps draft creation disabled", async () => {
    const user = userEvent.setup();
    api.post.mockResolvedValueOnce({
      data: {
        cover_letter: "Generated draft content for Backend Engineer.",
        job_title: "Backend Engineer",
        company: "Example Labs",
      },
    });

    renderPage();
    await screen.findByLabelText("Resume");
    await user.selectOptions(screen.getByLabelText("Saved job"), "8");
    await user.click(screen.getByRole("button", { name: "Generate Cover Letter" }));

    const editor = await screen.findByDisplayValue(
      "Generated draft content for Backend Engineer.",
    );
    await user.clear(editor);
    await user.type(editor, "Edited cover letter text.");
    expect(editor.value).toBe("Edited cover letter text.");
    expect(screen.getByRole("button", { name: "Create Gmail Draft" }).disabled).toBe(true);
  });

  it("surfaces safe backend error messages for 404 unavailable resume, 502, and empty 200 responses", async () => {
    const user = userEvent.setup();
    api.post
      .mockRejectedValueOnce({
        response: {
          status: 404,
          data: {
            error: {
              code: "resume_file_unavailable",
              message: "The resume file is unavailable.",
            },
          },
        },
      })
      .mockRejectedValueOnce({
        response: {
          status: 502,
          data: {
            error: {
              code: "invalid_ai_response",
              message: "The AI provider returned an invalid cover letter. Please try again.",
            },
          },
        },
      })
      .mockResolvedValueOnce({
        data: {
          cover_letter: "   ",
          job_title: "Backend Engineer",
          company: "Example Labs",
        },
      });

    renderPage();
    await screen.findByLabelText("Resume");
    await user.selectOptions(screen.getByLabelText("Saved job"), "8");
    await user.click(screen.getByRole("button", { name: "Generate Cover Letter" }));
    expect(await screen.findByText("The resume file is unavailable.")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Generate Cover Letter" }));
    expect(
      await screen.findByText("The AI provider returned an invalid cover letter. Please try again."),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(
      await screen.findByText("The AI provider returned an empty cover letter. Please retry."),
    ).toBeTruthy();
  });
});
