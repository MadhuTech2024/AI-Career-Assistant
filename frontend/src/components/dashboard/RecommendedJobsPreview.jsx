import {
  AlertCircle,
  ArrowRight,
  BriefcaseBusiness,
  LoaderCircle,
  Sparkles,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { getMatchedRecommendations } from "../../services/jobService.js";

function getError(error) {
  const status = error?.response?.status;
  if (status === 404) {
    return error?.response?.data?.error?.code === "resume_not_found"
      ? "Upload a resume to see jobs matched automatically to your skills."
      : "Recommendations are not available for this resume.";
  }
  if (status === 422) {
    return "This resume has no extractable text. Upload a text-based PDF to continue.";
  }
  if (status >= 500) {
    return "The server could not load job matches right now. Please retry.";
  }
  return error?.response
    ? "Could not load recommendations right now."
    : "Could not reach the server. Check your connection and retry.";
}

export default function RecommendedJobsPreview() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const requestController = useRef(null);

  const loadRecommendations = useCallback(async () => {
    requestController.current?.abort();
    const controller = new AbortController();
    requestController.current = controller;
    setLoading(true);
    setError("");
    try {
      const response = await getMatchedRecommendations({
        limit: 3,
        signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        setData(response);
      }
    } catch (requestError) {
      if (requestError?.code !== "ERR_CANCELED" && !controller.signal.aborted) {
        setError(getError(requestError));
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadRecommendations();
    return () => requestController.current?.abort();
  }, [loadRecommendations]);

  return (
    <article className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a]">
      <div className="flex items-center justify-between gap-3 border-b border-white/[0.06] px-5 py-4">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-slate-100">
            Jobs matched to your resume
          </h2>
          <p className="mt-1 text-[11px] text-slate-500">
            Automatic skill & role matching from your primary resume
          </p>
        </div>
        <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-violet-400/10 text-violet-300">
          <Sparkles aria-hidden="true" size={15} />
        </span>
      </div>

      {loading ? (
        <div
          className="flex items-center justify-center gap-2 px-5 py-9 text-xs text-slate-500"
          role="status"
        >
          <LoaderCircle aria-hidden="true" className="animate-spin" size={14} />
          Matching jobs to your resume…
        </div>
      ) : error ? (
        <div className="px-5 py-6">
          <p className="flex items-start gap-2 text-xs leading-5 text-slate-400" role="alert">
            <AlertCircle aria-hidden="true" className="mt-0.5 shrink-0 text-amber-300" size={14} />
            {error}
          </p>
          <div className="mt-3 flex items-center gap-4">
            <button
              className="min-h-9 text-[11px] font-medium text-violet-300 hover:text-violet-200"
              onClick={() => void loadRecommendations()}
              type="button"
            >
              Retry matches
            </button>
            <Link
              className="min-h-9 inline-flex items-center text-[11px] text-slate-400 hover:text-white"
              to="/resume-analyzer"
            >
              Upload resume
            </Link>
          </div>
        </div>
      ) : data?.total_jobs === 0 ? (
        <div className="px-5 py-7 text-center">
          <BriefcaseBusiness aria-hidden="true" className="mx-auto text-slate-600" size={20} />
          <p className="mt-2 text-xs text-slate-400">
            Save jobs in Job Search to see automatic resume-based matches.
          </p>
          <Link
            className="mt-3 inline-flex min-h-9 items-center gap-1 text-[11px] text-violet-300 hover:text-violet-200"
            to="/job-search"
          >
            Discover jobs <ArrowRight aria-hidden="true" size={12} />
          </Link>
        </div>
      ) : data?.recommendations?.length ? (
        <>
          <div className="divide-y divide-white/[0.05]">
            {data.recommendations.slice(0, 3).map((job) => (
              <div
                className="flex min-w-0 items-center gap-3 px-5 py-3.5"
                key={job.job_id}
              >
                <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-violet-400/10 text-violet-300">
                  <BriefcaseBusiness aria-hidden="true" size={15} />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium text-slate-200">
                    {job.title}
                  </p>
                  <p className="mt-1 truncate text-[10px] text-slate-500">
                    {job.company}
                    {job.location ? ` · ${job.location}` : ""}
                  </p>
                  <Link
                    className="mt-1 inline-block min-h-6 text-[10px] text-violet-300 hover:text-violet-200"
                    to={`/job-recommendations?job_id=${job.job_id}`}
                  >
                    View match details
                  </Link>
                </div>
                <span className="shrink-0 rounded-full bg-emerald-400/[0.08] px-2 py-1 text-[10px] font-semibold text-emerald-300">
                  {job.match_score}%
                </span>
              </div>
            ))}
          </div>
          <Link
            className="flex min-h-10 items-center justify-center gap-1 border-t border-white/[0.06] py-3 text-[10px] font-medium text-slate-400 hover:text-white"
            to="/job-recommendations"
          >
            View all matched jobs <ArrowRight aria-hidden="true" size={13} />
          </Link>
        </>
      ) : (
        <div className="px-5 py-7 text-center text-xs text-slate-500">
          No eligible job descriptions are available to evaluate yet.
        </div>
      )}
    </article>
  );
}
