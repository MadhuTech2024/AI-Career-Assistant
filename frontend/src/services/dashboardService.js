import api from "../lib/api.js";

export async function getDashboardSummary({ signal } = {}) {
  const { data } = await api.get("/dashboard/summary", { signal });
  if (
    !data ||
    !Number.isInteger(data.resume_count) ||
    !Number.isInteger(data.job_count) ||
    !Number.isInteger(data.application_count) ||
    !Number.isInteger(data.interview_count) ||
    !Number.isInteger(data.offer_count) ||
    !Array.isArray(data.recent_activities) ||
    !data.application_status_summary ||
    !Array.isArray(data.recommendations_preview) ||
    !Array.isArray(data.upcoming_interviews) ||
    !Array.isArray(data.overdue_reminders)
  ) {
    throw new Error("Unexpected dashboard summary response.");
  }
  return data;
}
