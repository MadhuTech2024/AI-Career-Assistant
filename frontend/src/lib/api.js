import axios from "axios";

const configuredBaseUrl =
  typeof import.meta.env.VITE_API_BASE_URL === "string"
    ? import.meta.env.VITE_API_BASE_URL.trim()
    : "";

if (import.meta.env.PROD) {
  // Vercel proxies /api/v1 to Render. Always use the same-origin path in
  // production so stale or absolute environment values cannot bypass the proxy.
}

const api = axios.create({
  baseURL: import.meta.env.PROD ? "/api/v1" : configuredBaseUrl || "/api/v1",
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
  if (typeof config.url === "string" && config.url.startsWith("/")) {
    const queryIndex = config.url.indexOf("?");
    const path = queryIndex === -1 ? config.url : config.url.slice(0, queryIndex);
    const query = queryIndex === -1 ? "" : config.url.slice(queryIndex);
    if (path.length > 1 && path.endsWith("/")) {
      config.url = `${path.replace(/\/+$/, "")}${query}`;
    }
  }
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
          .then((refreshResponse) => {
            const newToken = refreshResponse?.data?.access_token;
            if (typeof newToken === "string" && newToken.length > 0) {
              api.setAccessToken(newToken);
              config.headers = config.headers || {};
              config.headers.Authorization = `Bearer ${newToken}`;
            } else if (config.headers?.Authorization) {
              delete config.headers.Authorization;
            }
            return api(config);
          })
          .catch(() => {
            api.clearAccessToken();
            return Promise.reject(error);
          });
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
