import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import api, { TOKEN_STORAGE_KEY } from "../lib/api.js";

const AuthContext = createContext(null);

function saveToken(token) {
  window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
}

function clearStoredToken() {
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(null);
  const [loading, setLoading] = useState(true);

  const clearSession = useCallback(() => {
    clearStoredToken();
    setUser(null);
    setToken(null);
  }, []);

  const refreshUser = useCallback(async () => {
    const activeToken =
      typeof window === "undefined"
        ? null
        : window.localStorage.getItem(TOKEN_STORAGE_KEY);
    if (!activeToken) {
      setUser(null);
      setToken(null);
      return null;
    }

    setToken(activeToken);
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

      saveToken(data.access_token);
      setToken(data.access_token);
      try {
        const { data: profile } = await api.get("/auth/me");
        setUser(profile);
        return profile;
      } catch (error) {
        clearSession();
        throw error;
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

      if (typeof data.access_token === "string" && data.access_token) {
        saveToken(data.access_token);
        setToken(data.access_token);
        try {
          const { data: profile } = await api.get("/auth/me");
          setUser(profile);
          return { user: profile, authenticated: true };
        } catch (error) {
          clearSession();
          throw error;
        }
      }

      return { user: data, authenticated: false };
    },
    [clearSession],
  );

  const logout = useCallback(() => {
    clearSession();
  }, [clearSession]);

  useEffect(() => {
    let active = true;
    const onUnauthorized = () => {
      clearSession();
      setLoading(false);
    };

    window.addEventListener("auth:unauthorized", onUnauthorized);

    async function restoreSession() {
      const savedToken = window.localStorage.getItem(TOKEN_STORAGE_KEY);
      if (!savedToken) {
        if (active) setLoading(false);
        return;
      }

      if (active) setToken(savedToken);
      try {
        const { data } = await api.get("/auth/me");
        if (active) setUser(data);
      } catch (error) {
        if (error?.response?.status === 401) {
          clearStoredToken();
          if (active) {
            setToken(null);
            setUser(null);
          }
        } else if (active) {
          setUser(null);
        }
      } finally {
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
    }),
    [user, token, loading, login, register, logout, refreshUser],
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
