import { Component } from "react";
import { AlertCircle, RefreshCw } from "lucide-react";
import { isRouteErrorResponse, Link, useRouteError } from "react-router-dom";

function FallbackUI({ title, message, onReset }) {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[#0b0b12] px-4 py-12 text-slate-100">
      <section
        className="w-full max-w-md rounded-2xl border border-rose-400/20 bg-[#11111a] p-6 text-center sm:p-8"
        role="alert"
      >
        <span className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-rose-400/10 text-rose-300">
          <AlertCircle aria-hidden="true" size={22} />
        </span>
        <h1 className="mt-4 text-lg font-semibold text-white">{title}</h1>
        <p className="mt-2 text-xs leading-5 text-slate-400">{message}</p>
        <div className="mt-6 flex flex-wrap items-center justify-center gap-2">
          <button
            className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-violet-500 px-4 text-xs font-semibold text-white transition hover:bg-violet-400"
            onClick={() => {
              if (onReset) onReset();
              window.location.reload();
            }}
            type="button"
          >
            <RefreshCw aria-hidden="true" size={14} />
            Reload page
          </button>
          <a
            className="inline-flex min-h-10 items-center rounded-xl border border-white/[0.1] px-4 text-xs font-medium text-slate-300 transition hover:bg-white/[0.05]"
            href="/dashboard"
          >
            Go to Dashboard
          </a>
        </div>
      </section>
    </main>
  );
}

export class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch(error, info) {
    // Keep error details minimal and avoid leaking sensitive state.
    console.error("Application rendering error:", error?.name || "Error", info?.componentStack?.slice(0, 200));
  }

  render() {
    if (this.state.hasError) {
      return (
        <FallbackUI
          message="An unexpected display error occurred. Reloading the page usually resolves it."
          onReset={() => this.setState({ hasError: false })}
          title="Something went wrong"
        />
      );
    }
    return this.props.children;
  }
}

export function RouteErrorElement() {
  const error = useRouteError();
  const isNotFound = isRouteErrorResponse(error) && error.status === 404;

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#0b0b12] px-4 py-12 text-slate-100">
      <section
        className="w-full max-w-md rounded-2xl border border-white/[0.08] bg-[#11111a] p-6 text-center sm:p-8"
        role="alert"
      >
        <span className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-rose-400/10 text-rose-300">
          <AlertCircle aria-hidden="true" size={22} />
        </span>
        <h1 className="mt-4 text-lg font-semibold text-white">
          {isNotFound ? "Page not found" : "Something went wrong"}
        </h1>
        <p className="mt-2 text-xs leading-5 text-slate-400">
          {isNotFound
            ? "The page you requested does not exist."
            : "This page ran into an unexpected error. Reload or return to your dashboard."}
        </p>
        <div className="mt-6 flex flex-wrap items-center justify-center gap-2">
          <button
            className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-violet-500 px-4 text-xs font-semibold text-white transition hover:bg-violet-400"
            onClick={() => window.location.reload()}
            type="button"
          >
            <RefreshCw aria-hidden="true" size={14} />
            Reload page
          </button>
          <Link
            className="inline-flex min-h-10 items-center rounded-xl border border-white/[0.1] px-4 text-xs font-medium text-slate-300 transition hover:bg-white/[0.05]"
            to="/dashboard"
          >
            Go to Dashboard
          </Link>
        </div>
      </section>
    </main>
  );
}

export default ErrorBoundary;
