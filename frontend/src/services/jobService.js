import api from "../lib/api.js";

const APPLICATION_STATUSES = [
  "Saved",
  "Applied",
  "Screening",
  "Assessment",
  "Interview",
  "Technical Interview",
  "HR Interview",
  "Rejected",
  "Offered",
  "Withdrawn",
  "Not Interested",
];
const RECOMMENDATIONS_CACHE_TTL_MS = 60_000;
const recommendationsCache = new Map();

export function invalidateRecommendationsCache() {
  recommendationsCache.clear();
}

export async function getJobs({ signal } = {}) {
  const { data } = await api.get("/jobs/", { signal });
  if (!Array.isArray(data?.jobs)) {
    throw new Error("Unexpected job list response.");
  }
  return data.jobs;
}

export async function getJobById(jobId, { signal } = {}) {
  const { data } = await api.get(`/jobs/${jobId}`, { signal });
  return data;
}

export async function createJob(payload, { signal } = {}) {
  const { data } = await api.post("/jobs/", payload, { signal });
  invalidateRecommendationsCache();
  return data;
}

export async function updateJobStatus(jobId, status, { signal } = {}) {
  if (!APPLICATION_STATUSES.includes(status)) {
    throw new Error("Unsupported application status.");
  }
  const { data } = await api.patch(
    `/jobs/${jobId}/status`,
    { status },
    { signal },
  );
  invalidateRecommendationsCache();
  return data;
}

export async function deleteJob(jobId, { signal } = {}) {
  const { data } = await api.delete(`/jobs/${jobId}`, { signal });
  invalidateRecommendationsCache();
  return data;
}

export async function matchJobToResume(jobId, resumeId, { signal } = {}) {
  const { data } = await api.post(
    `/jobs/${jobId}/match`,
    { resume_id: resumeId },
    { signal, timeout: 120_000 },
  );
  return data;
}

export async function getApplications({ status, signal } = {}) {
  const params = status && status !== "All" ? { status } : undefined;
  const { data } = await api.get("/applications/", { params, signal });
  if (!Array.isArray(data?.applications)) {
    throw new Error("Unexpected application list response.");
  }
  return data;
}

export async function deleteApplication(applicationId, { signal } = {}) {
  const { data } = await api.delete(`/applications/${applicationId}`, {
    signal,
  });
  invalidateRecommendationsCache();
  return data;
}

export async function getRecommendations({
  userId,
  resumeId,
  limit = 5,
  offset = 0,
  signal,
  forceRefresh = false,
} = {}) {
  for (const [key, value] of recommendationsCache) {
    if (Date.now() - value.createdAt >= RECOMMENDATIONS_CACHE_TTL_MS) {
      recommendationsCache.delete(key);
    }
  }
  const cacheScope = userId ?? "anonymous";
  const cacheKey = `${cacheScope}:${resumeId || "latest"}:${limit}:${offset}`;
  const cached = recommendationsCache.get(cacheKey);
  if (
    !forceRefresh &&
    cached &&
    Date.now() - cached.createdAt < RECOMMENDATIONS_CACHE_TTL_MS
  ) {
    return cached.data;
  }

  const { data } = await api.get("/recommendations/", {
    params: {
      ...(resumeId ? { resume_id: resumeId } : {}),
      limit,
      offset,
    },
    signal,
    timeout: 120_000,
  });
  if (!Array.isArray(data?.recommendations)) {
    throw new Error("Unexpected recommendations response.");
  }
  const cacheEntry = { createdAt: Date.now(), data };
  recommendationsCache.set(cacheKey, cacheEntry);
  recommendationsCache.set(
    `${cacheScope}:${data.resume_id}:${limit}:${offset}`,
    cacheEntry,
  );
  while (recommendationsCache.size > 50) {
    recommendationsCache.delete(recommendationsCache.keys().next().value);
  }
  return data;
}

export async function getMatchedRecommendations({
  resumeId,
  minScore = 0,
  role,
  location,
  experience,
  employmentType,
  skill,
  sort = "match_score",
  limit = 20,
  offset = 0,
  signal,
} = {}) {
  const params = {
    ...(resumeId ? { resume_id: resumeId } : {}),
    ...(minScore ? { min_score: minScore } : {}),
    ...(role ? { role } : {}),
    ...(location ? { location } : {}),
    ...(experience ? { experience } : {}),
    ...(employmentType ? { employment_type: employmentType } : {}),
    ...(skill ? { skill } : {}),
    sort,
    limit,
    offset,
  };
  const { data } = await api.get("/recommendations/matched", {
    params,
    signal,
    timeout: 30_000,
  });
  if (!Array.isArray(data?.recommendations)) {
    throw new Error("Unexpected matched recommendations response.");
  }
  return data;
}

export async function getResumeMatchStatus({ resumeId, signal } = {}) {
  const { data } = await api.get("/recommendations/status", {
    params: resumeId ? { resume_id: resumeId } : undefined,
    signal,
  });
  return data;
}

export async function refreshResumeMatches({
  resumeId,
  extraSkills = [],
  signal,
} = {}) {
  const { data } = await api.post(
    "/recommendations/refresh",
    {
      ...(resumeId ? { resume_id: resumeId } : {}),
      extra_skills: extraSkills,
    },
    { signal, timeout: 30_000 },
  );
  invalidateRecommendationsCache();
  return data;
}

export { APPLICATION_STATUSES };
