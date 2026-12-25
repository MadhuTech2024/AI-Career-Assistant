import { Eye, EyeOff, LockKeyhole, Mail, Sparkles, UserRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";

function signupError(error) {
  const status = error?.response?.status;
  if (status === 409) return "An account with this email already exists. Sign in instead.";
  if (status === 422) {
    const issues = error?.response?.data?.error?.issues;
    if (Array.isArray(issues) && issues.length > 0) {
      const messages = issues.map((issue) => {
        const field = Array.isArray(issue.location)
          ? issue.location.at(-1)
          : null;
        if (field === "email") return "Enter a valid email address.";
        if (field === "password") return "Use a password that meets the 12-character minimum.";
        if (field === "full_name") return "Enter your full name.";
        return "Check the submitted account details.";
      });
      return [...new Set(messages)].join(" ");
    }
    return "Some details are invalid. Check your name, email, and password requirements.";
  }
  if (status === 503) return "Registration is temporarily unavailable. Please try again.";
  if (status >= 500) return "Registration is temporarily unavailable. Please try again.";
  if (error?.request && !error?.response) return "Could not reach the server. Check your connection and try again.";
  if (error?.response) return "We couldn’t create your account. Please review your details.";
  return "Could not reach the server. Check your connection and try again.";
}

function getSafeReturnPath(value) {
  return typeof value === "string" &&
    value.startsWith("/") &&
    !value.startsWith("//")
    ? value
    : "/dashboard";
}

export default function SignupPage() {
  const { isAuthenticated, loading, register } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [successMessage, setSuccessMessage] = useState("");
  const submissionInProgressRef = useRef(false);
  const redirectTimerRef = useRef(null);

  const requestedPath = getSafeReturnPath(location.state?.from);

  useEffect(
    () => () => {
      if (redirectTimerRef.current !== null) {
        window.clearTimeout(redirectTimerRef.current);
      }
    },
    [],
  );

  if (!loading && isAuthenticated) {
    return <Navigate replace to={requestedPath || "/dashboard"} />;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (submissionInProgressRef.current) return;
    setErrorMessage("");
    setSuccessMessage("");

    const name = fullName.trim();
    const normalizedEmail = email.trim();
    const passwordBytes = new TextEncoder().encode(password).length;
    if (!name || !normalizedEmail || !password || !confirmPassword) {
      setErrorMessage("Complete all fields to create your account.");
      return;
    }
    if (name.length > 200) {
      setErrorMessage("Full name must be 200 characters or fewer.");
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalizedEmail)) {
      setErrorMessage("Enter a valid email address.");
      return;
    }
    if (password.length < 12) {
      setErrorMessage("Password must be at least 12 characters.");
      return;
    }
    if (passwordBytes > 72) {
      setErrorMessage("Password must be no more than 72 UTF-8 bytes.");
      return;
    }
    if (!password.trim()) {
      setErrorMessage("Password cannot contain only whitespace.");
      return;
    }
    if (password !== confirmPassword) {
      setErrorMessage("Passwords do not match.");
      return;
    }

    submissionInProgressRef.current = true;
    setSubmitting(true);
    let registrationSucceeded = false;
    try {
      await register(name, normalizedEmail, password);
      registrationSucceeded = true;
      setSuccessMessage("Your account was created. Redirecting to sign in…");
      redirectTimerRef.current = window.setTimeout(() => {
        navigate("/login", {
          replace: true,
          state: {
            from: location.state?.from ? requestedPath : undefined,
            message: "Your account was created. Sign in to continue.",
            email: normalizedEmail,
          },
        });
      }, 1000);
    } catch (error) {
      setErrorMessage(signupError(error));
    } finally {
      if (!registrationSucceeded) submissionInProgressRef.current = false;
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
              Start your journey
            </p>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-white">
              Create your account
            </h1>
            <p className="mt-2 text-sm leading-6 text-slate-400">
              Build a more focused, confident job search.
            </p>
          </div>

          {errorMessage && (
            <p
              className="mb-4 rounded-lg border border-rose-400/15 bg-rose-400/[0.05] px-3 py-2 text-xs text-rose-200"
              role="alert"
            >
              {errorMessage}
            </p>
          )}
          {successMessage && (
            <p
              className="mb-4 rounded-lg border border-emerald-400/15 bg-emerald-400/[0.05] px-3 py-2 text-xs text-emerald-200"
              role="status"
            >
              {successMessage}
            </p>
          )}

          <form className="space-y-4" onSubmit={handleSubmit}>
            <div>
              <label
                className="mb-1.5 block text-xs font-medium text-slate-300"
                htmlFor="signup-name"
              >
                Full name
              </label>
              <div className="flex min-h-11 items-center gap-2.5 rounded-xl border border-white/[0.08] bg-[#0d0d15] px-3.5 focus-within:border-violet-400/50 focus-within:ring-2 focus-within:ring-violet-400/10">
                <UserRound aria-hidden="true" className="text-slate-500" size={16} />
                <input
                  autoComplete="name"
                  className="w-full bg-transparent py-2 text-sm text-slate-100 outline-none placeholder:text-slate-600"
                  id="signup-name"
                  maxLength={200}
                  onChange={(event) => setFullName(event.target.value)}
                  placeholder="Your name"
                  required
                  value={fullName}
                />
              </div>
            </div>

            <div>
              <label
                className="mb-1.5 block text-xs font-medium text-slate-300"
                htmlFor="signup-email"
              >
                Email address
              </label>
              <div className="flex min-h-11 items-center gap-2.5 rounded-xl border border-white/[0.08] bg-[#0d0d15] px-3.5 focus-within:border-violet-400/50 focus-within:ring-2 focus-within:ring-violet-400/10">
                <Mail aria-hidden="true" className="text-slate-500" size={16} />
                <input
                  autoComplete="email"
                  className="w-full bg-transparent py-2 text-sm text-slate-100 outline-none placeholder:text-slate-600"
                  id="signup-email"
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="you@example.com"
                  required
                  type="email"
                  value={email}
                />
              </div>
            </div>

            <PasswordField
              id="signup-password"
              label="Password"
              onChange={setPassword}
              show={showPassword}
              toggle={() => setShowPassword((visible) => !visible)}
              value={password}
            />
            <p className="-mt-2 text-[10px] leading-4 text-slate-500">
              Use at least 12 characters and no more than 72 UTF-8 bytes.
            </p>
            <PasswordField
              id="signup-confirm-password"
              label="Confirm password"
              onChange={setConfirmPassword}
              show={showConfirmPassword}
              toggle={() =>
                setShowConfirmPassword((visible) => !visible)
              }
              value={confirmPassword}
            />

            <button
              className="mt-2 inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl bg-violet-500 px-4 py-3 text-sm font-semibold text-white transition hover:bg-violet-400 disabled:cursor-not-allowed disabled:opacity-55"
              disabled={submitting || loading || Boolean(successMessage)}
              type="submit"
            >
              {submitting ? "Creating account…" : "Create account"}
            </button>
          </form>

          <p className="mt-6 text-center text-xs text-slate-500">
            Already have an account?{" "}
            <Link
              className="font-medium text-violet-300 hover:text-violet-200"
              state={location.state?.from ? { from: requestedPath } : undefined}
              to="/login"
            >
              Sign in
            </Link>
          </p>
        </div>
      </section>
    </main>
  );
}

function PasswordField({ id, label, onChange, show, toggle, value }) {
  return (
    <div>
      <label
        className="mb-1.5 block text-xs font-medium text-slate-300"
        htmlFor={id}
      >
        {label}
      </label>
      <div className="flex min-h-11 items-center gap-2.5 rounded-xl border border-white/[0.08] bg-[#0d0d15] px-3.5 focus-within:border-violet-400/50 focus-within:ring-2 focus-within:ring-violet-400/10">
        <LockKeyhole
          aria-hidden="true"
          className="text-slate-500"
          size={16}
        />
        <input
          autoComplete="new-password"
          className="w-full bg-transparent py-2 text-sm text-slate-100 outline-none placeholder:text-slate-600"
          id={id}
          onChange={(event) => onChange(event.target.value)}
          placeholder={label}
          required
          type={show ? "text" : "password"}
          value={value}
        />
        <button
          aria-label={show ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
          className="shrink-0 rounded-md p-1 text-slate-500 hover:text-slate-200"
          onClick={toggle}
          type="button"
        >
          {show ? (
            <EyeOff aria-hidden="true" size={16} />
          ) : (
            <Eye aria-hidden="true" size={16} />
          )}
        </button>
      </div>
    </div>
  );
}
