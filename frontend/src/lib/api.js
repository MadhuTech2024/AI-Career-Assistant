import axios from "axios";

export const TOKEN_STORAGE_KEY = "access_token";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1",
  timeout: 15_000,
  headers: {
    Accept: "application/json",
  },
});

let unauthorizedEventDispatched = false;

api.interceptors.request.use((config) => {
  if (typeof window !== "undefined") {
    const accessToken = window.localStorage.getItem(TOKEN_STORAGE_KEY);
    if (accessToken) {
      config.headers.Authorization = `Bearer ${accessToken}`;
    }
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (
      error?.response?.status === 401 &&
      typeof window !== "undefined" &&
      window.localStorage.getItem(TOKEN_STORAGE_KEY) &&
      !unauthorizedEventDispatched
    ) {
      unauthorizedEventDispatched = true;
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
      window.dispatchEvent(new Event("auth:unauthorized"));
      queueMicrotask(() => {
        unauthorizedEventDispatched = false;
      });
    }
    return Promise.reject(error);
  },
);

export default api;
