import api from "../lib/api.js";

export const INTERVIEW_TYPES = [
  ["screening", "Screening"],
  ["assessment", "Assessment"],
  ["technical", "Technical"],
  ["hr", "HR"],
  ["managerial", "Managerial"],
  ["final", "Final"],
  ["other", "Other"],
];

export const INTERVIEW_STATUSES = [
  ["scheduled", "Scheduled"],
  ["rescheduled", "Rescheduled"],
  ["completed", "Completed"],
  ["cancelled", "Cancelled"],
];

export async function listInterviews({
  status,
  interview_type,
  sort = "asc",
  limit = 50,
  offset = 0,
  signal,
} = {}) {
  const { data } = await api.get("/interviews/", {
    params: { status, interview_type, sort, limit, offset },
    signal,
  });
  if (!Array.isArray(data?.interviews)) {
    throw new Error("Unexpected interview list response.");
  }
  return data;
}

export async function getInterview(interviewId, { signal } = {}) {
  const { data } = await api.get(`/interviews/${interviewId}`, { signal });
  return data;
}

export async function createInterview(payload, { signal } = {}) {
  const { data } = await api.post("/interviews/", payload, { signal });
  return data;
}

export async function updateInterview(interviewId, payload, { signal } = {}) {
  const { data } = await api.patch(`/interviews/${interviewId}`, payload, {
    signal,
  });
  return data;
}

export async function rescheduleInterview(
  interviewId,
  payload,
  { signal } = {},
) {
  const { data } = await api.post(
    `/interviews/${interviewId}/reschedule`,
    payload,
    { signal },
  );
  return data;
}

export async function completeInterview(interviewId, { signal } = {}) {
  const { data } = await api.post(
    `/interviews/${interviewId}/complete`,
    {},
    { signal },
  );
  return data;
}

export async function cancelInterview(interviewId, { signal } = {}) {
  const { data } = await api.post(
    `/interviews/${interviewId}/cancel`,
    {},
    { signal },
  );
  return data;
}
