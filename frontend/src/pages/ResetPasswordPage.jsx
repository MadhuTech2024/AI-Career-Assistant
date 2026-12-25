import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import api from "../lib/api.js";

export default function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const token = searchParams.get("token") || "";

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    if (!token) {
      setError("This password reset link is missing its reset token.");
      return;
    }
    if (password.length < 12) {
      setError("Password must be at least 12 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (new TextEncoder().encode(password).length > 72) {
      setError("Password must be no more than 72 UTF-8 bytes.");
      return;
    }
    setSubmitting(true);
    try {
      const { data } = await api.post("/auth/reset-password", {
        token,
        password,
      });
      setMessage(data.message);
    } catch (requestError) {
      setError(
        requestError?.response?.data?.error?.message ||
          "The reset request could not be completed.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#0b0b12] px-4 py-10 text-slate-100">
      <section className="w-full max-w-md rounded-2xl border border-white/[0.08] bg-[#11111a] p-6 sm:p-8">
        <h1 className="text-2xl font-semibold text-white">Choose a new password</h1>
        {message && <p className="mt-5 text-sm text-emerald-300" role="status">{message}</p>}
        {error && <p className="mt-5 text-sm text-rose-300" role="alert">{error}</p>}
        <form className="mt-5 space-y-4" noValidate onSubmit={handleSubmit}>
          <label className="block text-xs text-slate-300" htmlFor="new-password">New password</label>
          <input id="new-password" className="min-h-11 w-full rounded-xl border border-white/[0.08] bg-[#0d0d15] px-3.5 text-sm" type="password" minLength={12} required value={password} onChange={(event) => setPassword(event.target.value)} />
          <label className="block text-xs text-slate-300" htmlFor="confirm-password">Confirm password</label>
          <input id="confirm-password" className="min-h-11 w-full rounded-xl border border-white/[0.08] bg-[#0d0d15] px-3.5 text-sm" type="password" minLength={12} required value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} />
          <button className="min-h-11 w-full rounded-xl bg-violet-500 px-4 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-55" disabled={submitting} type="submit">
            {submitting ? "Resetting…" : "Reset password"}
          </button>
        </form>
        <Link className="mt-5 inline-block text-xs text-violet-300" to="/login">Back to sign in</Link>
      </section>
    </main>
  );
}
