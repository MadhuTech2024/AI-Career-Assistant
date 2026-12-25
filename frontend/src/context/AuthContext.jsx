import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import api from "../lib/api.js";

const AuthContext = createContext(null);

function getCookie(name) {
  if (typeof document === "undefined") return null;
  const prefix = `${name}=`;
  const match = document.cookie
    .split(";")
    .map((value) => value.trim())
    .find((value) => value.startsWith(prefix));
  return match ? decodeURIComponent(match.slice(prefix.length)) : null;
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(null);
  const [loading, setLoading] = useState(true);
  const restoreRequestRef = useRef(null);

  const clearSession = useCallback(() => {
    api.clearAccessToken?.();
    setUser(null);
    setToken(null);
  }, []);

  const refreshUser = useCallback(async () => {
    const { data } = await api.get("/auth/me");
    setUser(data);
    return data;
  }, []);

  const login = useCallback(
    async (email, password) => {
      const { data } = await api.post("/auth/login", { email, password });
      if (typeof data.access_token !== "string" || !data.access_token) {
        throw new Error("The server did not return a valid sign-in session.");
      }
      api.setAccessToken?.(data.access_token);
      setToken("cookie-session");
      try {
        const { data: profile } = await api.get("/auth/me");
        setUser(profile);
        return profile;
      } catch (error) {
        clearSession();
        const sessionError = new Error(
          "Credentials were accepted, but the authenticated profile could not be loaded.",
        );
        sessionError.name = "AuthenticationSessionError";
        sessionError.code = "AUTH_SESSION_RESTORE_FAILED";
        sessionError.response = error?.response;
        throw sessionError;
      }
    },
    [clearSession],
  );

  const register = useCallback(
    async (fullName, email, password) => {
      const { data } = await api.post("/auth/register", {
        full_name: fullName,
        email,
        password,
      });
      return data;
    },
    [],
  );

  const logout = useCallback(async () => {
    const csrfToken = getCookie("csrf_token");
    try {
      await api.post(
        "/auth/logout",
        {},
        csrfToken
          ? { headers: { "X-CSRF-Token": csrfToken } }
          : undefined,
      );
    } finally {
      clearSession();
    }
  }, [clearSession]);

  const refreshSession = useCallback(async () => {
    const csrfToken = getCookie("csrf_token");
    if (!csrfToken) return null;
    try {
      const { data } = await api.post(
        "/auth/refresh",
        {},
        { headers: { "X-CSRF-Token": csrfToken } },
      );
      api.setAccessToken?.(data?.access_token);
      return await refreshUser();
    } catch {
      clearSession();
      return null;
    }
  }, [clearSession, refreshUser]);

  useEffect(() => {
    let active = true;
    const onUnauthorized = () => {
      clearSession();
      setLoading(false);
    };

    window.addEventListener("auth:unauthorized", onUnauthorized);

    async function restoreSession() {
      try {
        if (!restoreRequestRef.current) {
          restoreRequestRef.current = api.get("/auth/me");
        }
        const { data } = await restoreRequestRef.current;
        if (active) {
          setUser(data);
          setToken("cookie-session");
        }
      } catch (error) {
        if (error?.response?.status === 401) {
          const refreshed = await refreshSession();
          if (active && !refreshed) {
            setToken(null);
            setUser(null);
          } else if (active) {
            setToken("cookie-session");
          }
        } else if (active) {
          setUser(null);
        }
      } finally {
        restoreRequestRef.current = null;
        if (active) setLoading(false);
      }
    }

    void restoreSession();
    return () => {
      active = false;
      window.removeEventListener("auth:unauthorized", onUnauthorized);
    };
  }, []);

  const value = useMemo(
    () => ({
      user,
      token,
      isAuthenticated: Boolean(user && token),
      loading,
      login,
      register,
      logout,
      refreshUser,
      refreshSession,
    }),
    [user, token, loading, login, register, logout, refreshUser, refreshSession],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return context;
}
