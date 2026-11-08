import api from "../lib/api.js";

export async function getJobDiscoveryProviders({ signal } = {}) {
  const { data } = await api.get("/job-discovery/providers", { signal });
  if (!Array.isArray(data?.providers)) {
    throw new Error("Unexpected job provider response.");
  }
  return data;
}

export async function searchDiscoveredJobs(payload, { signal } = {}) {
  const { data } = await api.post("/job-discovery/search", payload, {
    signal,
    timeout: 30_000,
  });
  if (!Array.isArray(data?.jobs) || !Array.isArray(data?.providers)) {
    throw new Error("Unexpected job search response.");
  }
  return data;
}

export async function saveDiscoveredJob(job, { signal } = {}) {
  const { data } = await api.post("/job-discovery/save", job, { signal });
  return data;
}

export async function getDiscoverySavedJobs({
  archived = false,
  limit = 50,
  offset = 0,
  signal,
} = {}) {
  const { data } = await api.get("/job-discovery/saved", {
    params: { archived, limit, offset },
    signal,
  });
  if (!Array.isArray(data?.jobs)) {
    throw new Error("Unexpected saved jobs response.");
  }
  return data;
}

export async function updateDiscoverySavedJob(jobId, payload, { signal } = {}) {
  const { data } = await api.patch(
    `/job-discovery/saved/${jobId}`,
    payload,
    { signal },
  );
  return data;
}

export async function deleteDiscoverySavedJob(jobId, { signal } = {}) {
  const { data } = await api.delete(`/job-discovery/saved/${jobId}`, { signal });
  return data;
}
