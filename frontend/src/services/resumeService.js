import api from "../lib/api.js";
import { invalidateRecommendationsCache } from "./jobService.js";

const RESUME_ANALYSIS_TIMEOUT_MS = 120_000;

export async function uploadResume(
  file,
  { signal, onUploadProgress, versionOfResumeId } = {},
) {
  const formData = new FormData();
  formData.append("file", file);
  const endpoint = versionOfResumeId
    ? `/resumes/${versionOfResumeId}/versions`
    : "/resumes/upload";
  const { data } = await api.post(endpoint, formData, {
    timeout: RESUME_ANALYSIS_TIMEOUT_MS,
    signal,
    onUploadProgress,
  });
  invalidateRecommendationsCache();
  return data;
}

export async function getResumes({ signal } = {}) {
  const { data } = await api.get("/resumes/", { signal });
  if (!Array.isArray(data?.resumes)) {
    throw new Error("Unexpected resume list response.");
  }
  return data.resumes;
}

export async function getResumeById(resumeId, { signal } = {}) {
  const { data } = await api.get(`/resumes/${resumeId}`, { signal });
  return data;
}

export async function deleteResume(resumeId, { signal } = {}) {
  const { data } = await api.delete(`/resumes/${resumeId}`, { signal });
  invalidateRecommendationsCache();
  return data;
}

export async function analyzeResume(resumeId, { signal } = {}) {
  const { data } = await api.post(
    `/resumes/${resumeId}/analyze`,
    null,
    {
      timeout: RESUME_ANALYSIS_TIMEOUT_MS,
      signal,
    },
  );
  return data;
}

export async function updateResumeTechnicalSkills(
  resumeId,
  technicalSkills,
  { signal } = {},
) {
  const { data } = await api.patch(
    `/resumes/${resumeId}/skills`,
    { technical_skills: technicalSkills },
    { signal },
  );
  invalidateRecommendationsCache();
  return data;
}

export async function setPrimaryResume(resumeId, { signal } = {}) {
  const { data } = await api.put(`/resumes/${resumeId}/primary`, null, {
    signal,
  });
  return data;
}

export async function getResumeAnalyses(resumeId, { signal } = {}) {
  const { data } = await api.get(`/resumes/${resumeId}/analyses`, { signal });
  if (!Array.isArray(data?.analyses)) {
    throw new Error("Unexpected resume analysis history response.");
  }
  return data.analyses;
}

export async function getResumeFile(
  resumeId,
  { download = false, signal } = {},
) {
  const { data } = await api.get(`/resumes/${resumeId}/file`, {
    params: download ? { download: true } : undefined,
    responseType: "blob",
    signal,
  });
  return data;
}
