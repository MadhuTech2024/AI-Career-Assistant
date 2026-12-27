import api from "../lib/api.js";

const AGENT_TOOLS = new Set([
  "resume_analysis",
  "job_discovery",
  "saved_job_search",
  "resume_matching",
  "career_recommendation",
  "application_tracking",
]);

export async function checkAgentApi({ signal } = {}) {
  const { data } = await api.get("/ai/status", {
    signal,
    timeout: 8_000,
  });
  if (data?.provider === "gemini" && typeof data?.configured === "boolean") {
    return data;
  }
  const fallback = await api.get("/test", {
    signal,
    timeout: 5_000,
  });
  if (fallback?.data?.status !== "ok") {
    throw new Error("The backend health check returned an unexpected response.");
  }
  return { provider: "gemini", configured: true, status: "ok" };
}

export async function sendAgentMessage(payload, { signal } = {}) {
  const { data } = await api.post("/agent/chat", payload, {
    signal,
    timeout: 120_000,
  });

  if (
    typeof data?.assistant_message !== "string" ||
    !data.assistant_message.trim() ||
    !Array.isArray(data.tools_used) ||
    !data.tools_used.every((tool) => AGENT_TOOLS.has(tool)) ||
    !Array.isArray(data.structured_results)
  ) {
    throw new Error("The assistant returned an invalid response. Please retry.");
  }
  return data;
}

export function getAgentErrorMessage(error) {
  if (error?.code === "ECONNABORTED" || error?.code === "ETIMEDOUT") {
    return "The assistant took too long to respond. Please retry.";
  }
  if (!error?.response) {
    return "The assistant could not be reached. Check your connection and retry.";
  }

  const status = error.response.status;
  const { code, message } = error.response.data?.error || {};
  if (status === 401) return "Your session has expired. Sign in again to continue.";
  if (status === 403) return "You do not have permission to complete that action.";
  if (code === "ai_invalid_api_key") {
    return "The backend Gemini API key was rejected. Ask the administrator to verify the server configuration.";
  }
  if (code === "ai_provider_access_denied") {
    return "Gemini denied access for the backend API key. Verify key restrictions and API access.";
  }
  if (code === "ai_service_unavailable") {
    return message || "AI assistant is not configured on the backend server. Set GEMINI_API_KEY in Render.";
  }
  if (code === "ai_model_unavailable") {
    return "The configured Gemini model is unavailable to the backend project.";
  }
  if (code === "ai_schema_incompatible") {
    return "The Gemini API rejected the assistant response format. The backend configuration needs attention.";
  }
  if (code === "ai_provider_timeout") {
    return "The assistant timed out while waiting for Gemini. Please retry.";
  }
  if (code === "ai_provider_unavailable") {
    return "Gemini is temporarily unavailable. Please retry shortly.";
  }
  if (code === "ai_invalid_request") {
    return "Gemini rejected the assistant request. Please retry or contact support if it continues.";
  }
  if (code === "ai_response_blocked") {
    return "The AI provider blocked this request. Rephrase it and try again.";
  }
  if (code === "ai_rate_limited") {
    return message || "The AI service is rate limited or out of quota. Try again later.";
  }
  if (status === 404) return message || "The selected resume or job could not be found.";
  if (status === 422) return message || "Check your message and selected items, then retry.";
  if (status === 429) return message || "The AI service is rate limited. Please try again later.";
  if (status >= 500) return message || "The assistant is temporarily unavailable. Please retry.";
  return message || "The request could not be completed. Please retry.";
}
