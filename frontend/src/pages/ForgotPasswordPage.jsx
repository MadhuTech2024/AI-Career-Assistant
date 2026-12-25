import { Mail } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import api from "../lib/api.js";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    const normalizedEmail = email.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalizedEmail)) {
      setError("Enter a valid email address.");
      return;
    }
    setSubmitting(true);
    setMessage("");
    try {
      const { data } = await api.post(
        "/auth/forgot-password",
        { email: normalizedEmail },
        { timeout: 60_000 },
      );
      setMessage(data.message);
    } catch (requestError) {
      if (requestError?.response?.status === 429) {
        setError("Too many reset requests. Please wait and try again.");
      } else if (
        requestError?.code === "ECONNABORTED" ||
        requestError?.code === "ETIMEDOUT"
      ) {
        setError(
          "The request timed out. It may still have been processed; wait before trying again.",
        );
      } else if (!requestError?.response) {
        setError("Could not reach the server. Check your connection and try again.");
      } else {
        setMessage(
          "If an account exists for that email and email delivery is available, password reset instructions will be sent.",
        );
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#0b0b12] px-4 py-10 text-slate-100">
      <section className="w-full max-w-md rounded-2xl border border-white/[0.08] bg-[#11111a] p-6 sm:p-8">
        <h1 className="text-2xl font-semibold text-white">Reset your password</h1>
        <p className="mt-2 text-sm leading-6 text-slate-400">
          Enter your email address. Reset instructions are sent only if the account exists.
        </p>
        {message && (
          <p className="mt-5 rounded-xl border border-emerald-400/15 bg-emerald-400/[0.05] px-3 py-2 text-xs text-emerald-200" role="status">
            {message}
          </p>
        )}
        {error && (
          <p className="mt-5 rounded-xl border border-rose-400/15 bg-rose-400/[0.05] px-3 py-2 text-xs text-rose-200" role="alert">
            {error}
          </p>
        )}
        <form className="mt-5 space-y-4" noValidate onSubmit={handleSubmit}>
          <label className="block text-xs font-medium text-slate-300" htmlFor="forgot-email">
            Email address
          </label>
          <div className="flex min-h-11 items-center gap-2 rounded-xl border border-white/[0.08] bg-[#0d0d15] px-3.5">
            <Mail aria-hidden="true" className="text-slate-500" size={16} />
            <input
              id="forgot-email"
              className="w-full bg-transparent py-2 text-sm outline-none"
              type="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </div>
          <button className="min-h-11 w-full rounded-xl bg-violet-500 px-4 text-sm font-semibold text-white disabled:opacity-55" disabled={submitting}>
            {submitting ? "Submitting…" : "Send reset instructions"}
          </button>
        </form>
        <Link className="mt-5 inline-block text-xs text-violet-300" to="/login">
          Back to sign in
        </Link>
      </section>
    </main>
  );
}
