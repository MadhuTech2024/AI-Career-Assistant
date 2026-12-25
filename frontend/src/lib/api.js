import axios from "axios";

const configuredBaseUrl =
  typeof import.meta.env.VITE_API_BASE_URL === "string"
    ? import.meta.env.VITE_API_BASE_URL.trim()
    : "";

if (import.meta.env.PROD) {
  if (!configuredBaseUrl) {
    throw new Error(
      "VITE_API_BASE_URL is required for production builds.",
    );
  }

  if (configuredBaseUrl !== "/api/v1") {
    try {
      const apiUrl = new URL(configuredBaseUrl);
      if (
        ["localhost", "127.0.0.1", "::1"].includes(apiUrl.hostname) ||
        apiUrl.protocol !== "https:"
      ) {
        throw new Error(
          "VITE_API_BASE_URL must use HTTPS and must not target localhost.",
        );
      }
    } catch (error) {
      if (error instanceof TypeError) {
        throw new Error(
          "VITE_API_BASE_URL must be /api/v1 or a valid absolute HTTPS URL.",
        );
      }
      throw error;
    }
  }
}

const api = axios.create({
  baseURL: configuredBaseUrl || "/api/v1",
  withCredentials: true,
  timeout: 15_000,
  headers: {
    Accept: "application/json",
  },
});

let accessToken = null;

api.setAccessToken = (token) => {
  accessToken =
    typeof token === "string" && token.length > 0 ? token : null;
};

api.clearAccessToken = () => {
  accessToken = null;
};

let unauthorizedEventDispatched = false;
let refreshPromise = null;

function getCookie(name) {
  if (typeof document === "undefined") return null;
  const prefix = `${name}=`;
  const match = document.cookie
    .split(";")
    .map((value) => value.trim())
    .find((value) => value.startsWith(prefix));
  return match ? decodeURIComponent(match.slice(prefix.length)) : null;
}

api.interceptors.request.use((config) => {
  if (accessToken) {
    config.headers = config.headers || {};
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const config = error?.config;
    const status = error?.response?.status;
    if (
      status === 401 &&
      config &&
      !config._authRetry &&
      !config.url?.endsWith("/auth/login") &&
      !config.url?.endsWith("/auth/register") &&
      !config.url?.endsWith("/auth/refresh") &&
      !config.url?.endsWith("/auth/logout")
    ) {
      const csrfToken = getCookie("csrf_token");
      if (csrfToken) {
        config._authRetry = true;
        if (!refreshPromise) {
          refreshPromise = api
            .post(
              "/auth/refresh",
              {},
              {
                headers: { "X-CSRF-Token": csrfToken },
                _authRetry: true,
              },
            )
            .finally(() => {
              refreshPromise = null;
            });
        }
        return refreshPromise
          .then(() => api(config))
          .catch(() => Promise.reject(error));
      }
    }
    if (
      status === 401 &&
      !config?.url?.endsWith("/auth/me") &&
      typeof window !== "undefined" &&
      !unauthorizedEventDispatched
    ) {
      unauthorizedEventDispatched = true;
      window.dispatchEvent(new Event("auth:unauthorized"));
      queueMicrotask(() => {
        unauthorizedEventDispatched = false;
      });
    }
    return Promise.reject(error);
  },
);

export default api;
