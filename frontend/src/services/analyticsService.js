import api from "../lib/api.js";

export async function getAnalyticsSummary({
  period = "90d",
  timezone = "UTC",
  signal,
} = {}) {
  const { data } = await api.get("/analytics/summary", {
    params: { period, timezone },
    signal,
  });
  if (!data?.applications || !data?.interviews || !data?.reminders || !data?.trends) {
    throw new Error("Unexpected analytics response.");
  }
  return data;
}
