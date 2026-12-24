import { ArrowLeft } from "lucide-react";
import { Link } from "react-router-dom";

export default function NotFoundPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[#0b0b12] px-4 text-slate-100">
      <section className="w-full max-w-md text-center">
        <p className="text-sm font-semibold uppercase tracking-[0.18em] text-violet-300">
          404
        </p>
        <h1 className="mt-3 text-3xl font-semibold text-white">
          Page not found
        </h1>
        <p className="mt-3 text-sm leading-6 text-slate-400">
          The page you requested does not exist or may have moved.
        </p>
        <Link
          className="mt-7 inline-flex min-h-11 items-center gap-2 rounded-xl bg-violet-500 px-4 py-3 text-sm font-semibold text-white hover:bg-violet-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-300"
          to="/dashboard"
        >
          <ArrowLeft aria-hidden="true" size={16} />
          Return to dashboard
        </Link>
      </section>
    </main>
  );
}
