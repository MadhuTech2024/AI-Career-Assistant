import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import ResumeAnalysisResults from "./ResumeAnalysisResults.jsx";

const analysis = {
  overall_score: 80,
  technical_skills: ["Python"],
  soft_skills: [],
  education: [],
  work_experience: [],
  projects: [],
  strengths: [],
  weaknesses: [],
  missing_skills: [],
  ats_compatibility: 75,
  improvement_recommendations: [],
  suggested_job_roles: [],
};

describe("ResumeAnalysisResults technical skills", () => {
  it("saves a reviewed technical-skill list", async () => {
    const onSaveTechnicalSkills = vi.fn().mockResolvedValue(undefined);
    render(
      <ResumeAnalysisResults
        analysis={analysis}
        analysisDate={new Date("2030-01-01T00:00:00Z")}
        canEditTechnicalSkills
        onSaveTechnicalSkills={onSaveTechnicalSkills}
        resumeFileName="resume.pdf"
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /review skills/i }));
    fireEvent.change(screen.getByLabelText(/technical skills, separated/i), {
      target: { value: "Python, FastAPI" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save skills/i }));

    await waitFor(() =>
      expect(onSaveTechnicalSkills).toHaveBeenCalledWith(["Python", "FastAPI"]),
    );
  });
});
