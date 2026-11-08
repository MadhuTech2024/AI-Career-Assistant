import api from "../lib/api.js";

export async function getApplicationActivity(
  applicationId,
  { event_type, limit = 20, offset = 0, since, until, signal } = {},
) {
  const { data } = await api.get(
    `/applications/${applicationId}/activity`,
    {
      params: { event_type, limit, offset, since, until },
      signal,
    },
  );
  if (!Array.isArray(data?.activities) || !Number.isInteger(data?.total)) {
    throw new Error("Unexpected application activity response.");
  }
  return data;
}
