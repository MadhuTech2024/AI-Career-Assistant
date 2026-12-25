import { Eye, EyeOff, LockKeyhole, Mail, Sparkles } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";

function loginError(error) {
  const status = error?.response?.status;
  if (error?.code === "AUTH_SESSION_RESTORE_FAILED") {
    if (status === 401) {
      return "Your credentials were accepted, but the browser session could not be verified. Check that cookies are enabled and the frontend/API cookie settings are compatible.";
    }
    if (status >= 500) {
      return "Your credentials were accepted, but your profile could not be loaded. Please try again.";
    }
    return "Your credentials were accepted, but sign-in could not be completed. Please try again.";
  }
  if (status === 401) return "The email or password is incorrect.";
  if (status === 422) return "Enter a valid email address and password.";
  if (status === 429) return "Too many sign-in attempts. Please wait and try again.";
  if (status >= 500) return "Sign-in is temporarily unavailable. Please try again.";
  if (error?.response) return "We couldn’t sign you in. Please check your details.";
  return "Could not reach the server. Check your connection and try again.";
}

function getSafeReturnPath(value) {
  return typeof value === "string" &&
    value.startsWith("/") &&
    !value.startsWith("//")
    ? value
    : "/dashboard";
}

export default function LoginPage() {
  const { isAuthenticated, loading, login } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [email, setEmail] = useState(() =>
    typeof location.state?.email === "string" ? location.state.email : "",
  );
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");

  const requestedPath = getSafeReturnPath(location.state?.from);
  const successMessage = location.state?.message;

  if (!loading && isAuthenticated) {
    return <Navigate replace to={requestedPath || "/dashboard"} />;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setErrorMessage("");
    const normalizedEmail = email.trim();
    if (!normalizedEmail || !password) {
      setErrorMessage("Enter your email and password.");
      return;
    }
    if (new TextEncoder().encode(password).length > 72) {
      setErrorMessage("Password must be no more than 72 UTF-8 bytes.");
      return;
    }

    setSubmitting(true);
    try {
      await login(normalizedEmail, password);
      navigate(requestedPath, { replace: true });
    } catch (error) {
      setErrorMessage(loginError(error));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#0b0b12] px-4 py-10 text-slate-100">
      <section className="w-full max-w-md">
        <Link
          aria-label="AI Career Assistant home"
          className="mx-auto mb-7 flex w-fit items-center gap-3"
          to="/login"
        >
          <span className="flex size-11 items-center justify-center rounded-xl bg-gradient-to-br from-violet-500 to-indigo-600 text-white shadow-lg shadow-violet-950/50">
            <Sparkles aria-hidden="true" size={21} />
          </span>
          <span>
            <span className="block text-sm font-semibold tracking-wide text-white">
              CareerPilot
            </span>
            <span className="mt-0.5 block text-[11px] text-slate-500">
              AI career workspace
            </span>
          </span>
        </Link>

        <div className="rounded-2xl border border-white/[0.08] bg-[#11111a] p-6 shadow-2xl shadow-black/20 sm:p-8">
          <div className="mb-6">
            <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-violet-300">
              Welcome back
            </p>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-white">
              Sign in to your account
            </h1>
            <p className="mt-2 text-sm leading-6 text-slate-400">
              Continue building your next career opportunity.
            </p>
          </div>

          {successMessage && (
            <p
              className="mb-4 rounded-lg border border-emerald-400/15 bg-emerald-400/[0.05] px-3 py-2 text-xs text-emerald-200"
              role="status"
            >
              {successMessage}
            </p>
          )}
          {errorMessage && (
            <p
              className="mb-4 rounded-lg border border-rose-400/15 bg-rose-400/[0.05] px-3 py-2 text-xs text-rose-200"
              role="alert"
            >
              {errorMessage}
            </p>
          )}

          <form className="space-y-4" onSubmit={handleSubmit}>
            <div>
              <label
                className="mb-1.5 block text-xs font-medium text-slate-300"
                htmlFor="login-email"
              >
                Email address
              </label>
              <div className="flex min-h-11 items-center gap-2.5 rounded-xl border border-white/[0.08] bg-[#0d0d15] px-3.5 focus-within:border-violet-400/50 focus-within:ring-2 focus-within:ring-violet-400/10">
                <Mail aria-hidden="true" className="text-slate-500" size={16} />
                <input
                  autoComplete="email"
                  className="w-full bg-transparent py-2 text-sm text-slate-100 outline-none placeholder:text-slate-600"
                  id="login-email"
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="you@example.com"
                  required
                  type="email"
                  value={email}
                />
              </div>
            </div>

            <div>
              <label
                className="mb-1.5 block text-xs font-medium text-slate-300"
                htmlFor="login-password"
              >
                Password
              </label>
              <div className="flex min-h-11 items-center gap-2.5 rounded-xl border border-white/[0.08] bg-[#0d0d15] px-3.5 focus-within:border-violet-400/50 focus-within:ring-2 focus-within:ring-violet-400/10">
                <LockKeyhole
                  aria-hidden="true"
                  className="text-slate-500"
                  size={16}
                />
                <input
                  autoComplete="current-password"
                  className="w-full bg-transparent py-2 text-sm text-slate-100 outline-none placeholder:text-slate-600"
                  id="login-password"
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="Your password"
                  required
                  type={showPassword ? "text" : "password"}
                  value={password}
                />
                <button
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="shrink-0 rounded-md p-1 text-slate-500 hover:text-slate-200"
                  onClick={() => setShowPassword((visible) => !visible)}
                  type="button"
                >
                  {showPassword ? (
                    <EyeOff aria-hidden="true" size={16} />
                  ) : (
                    <Eye aria-hidden="true" size={16} />
                  )}
                </button>
              </div>
              <div className="mt-2 text-right">
                <Link
                  className="text-xs font-medium text-violet-300 hover:text-violet-200"
                  to="/forgot-password"
                >
                  Forgot password?
                </Link>
              </div>
            </div>

            <button
              className="mt-2 inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl bg-violet-500 px-4 py-3 text-sm font-semibold text-white transition hover:bg-violet-400 disabled:cursor-not-allowed disabled:opacity-55"
              disabled={submitting || loading}
              type="submit"
            >
              {submitting ? "Signing in…" : "Sign in"}
            </button>
          </form>

          <p className="mt-6 text-center text-xs text-slate-500">
            Don’t have an account?{" "}
            <Link
              className="font-medium text-violet-300 hover:text-violet-200"
              state={location.state?.from ? { from: requestedPath } : undefined}
              to="/signup"
            >
              Create one
            </Link>
          </p>
        </div>
        <p className="mt-5 text-center text-[10px] leading-5 text-slate-600">
          Your password is sent securely and is not stored in your browser.
        </p>
      </section>
    </main>
  );
}
