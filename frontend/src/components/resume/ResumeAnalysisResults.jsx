import {
  Award,
  BriefcaseBusiness,
  CheckCircle2,
  GraduationCap,
  Lightbulb,
  ListChecks,
  Pencil,
  Printer,
  Save,
  ShieldCheck,
  Sparkles,
  Target,
  Wrench,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";

const sections = [
  { id: "overview", label: "Overview" },
  { id: "skills", label: "Skills" },
  { id: "education", label: "Education" },
  { id: "experience", label: "Experience" },
  { id: "projects", label: "Projects" },
  { id: "strengths", label: "Strengths" },
  { id: "weaknesses", label: "Weaknesses" },
  { id: "ats", label: "ATS Analysis" },
  { id: "recommendations", label: "Recommendations" },
  { id: "roles", label: "Suggested Roles" },
];

function ScoreCard({ label, score, description, tone = "violet" }) {
  const tones = {
    violet: "text-violet-200 from-violet-500/15 to-indigo-500/[0.03]",
    emerald: "text-emerald-200 from-emerald-500/15 to-teal-500/[0.03]",
  };
  return (
    <article
      className={`rounded-2xl border border-white/[0.07] bg-gradient-to-br ${tones[tone]} p-5`}
    >
      <p className="text-xs text-slate-400">{label}</p>
      <p className="mt-3 text-4xl font-semibold tracking-tight text-white">
        {score}
        <span className="ml-1 text-base font-normal text-slate-500">/ 100</span>
      </p>
      <div
        aria-label={`${label}: ${score} out of 100`}
        aria-valuemax="100"
        aria-valuemin="0"
        aria-valuenow={score}
        className="mt-4 h-2 overflow-hidden rounded-full bg-white/[0.08]"
        role="progressbar"
      >
        <div
          className="h-full rounded-full bg-gradient-to-r from-violet-500 to-fuchsia-400"
          style={{ width: `${score}%` }}
        />
      </div>
      <p className="mt-3 text-[11px] leading-5 text-slate-400">{description}</p>
    </article>
  );
}

function AnalysisSection({ id, title, icon: Icon, children }) {
  return (
    <section
      className="scroll-mt-24 rounded-2xl border border-white/[0.07] bg-[#11111a] p-5 sm:p-6"
      id={id}
    >
      <div className="mb-4 flex items-center gap-2.5">
        <Icon aria-hidden="true" className="text-violet-300" size={17} />
        <h3 className="text-sm font-semibold text-slate-100">{title}</h3>
      </div>
      {children}
    </section>
  );
}

function StringList({ items, emptyMessage }) {
  const values = Array.isArray(items)
    ? items.filter((item) => typeof item === "string" && item.trim())
    : [];
  if (!values.length) {
    return <p className="text-xs text-slate-500">{emptyMessage}</p>;
  }
  return (
    <ul className="space-y-2.5">
      {values.map((item, index) => (
        <li
          className="flex items-start gap-2.5 text-xs leading-5 text-slate-300"
          key={`${index}-${item}`}
        >
          <span
            aria-hidden="true"
            className="mt-[7px] size-1.5 shrink-0 rounded-full bg-violet-400"
          />
          <span>{item}</span>
        </li>
      ))}
    </ul>
  );
}

function SkillGroup({ title, items, tone }) {
  const values = Array.isArray(items)
    ? items.filter((item) => typeof item === "string" && item.trim())
    : [];
  return (
    <div className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-4">
      <h4 className="text-[11px] font-medium text-slate-400">{title}</h4>
      {values.length ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {values.map((skill, index) => (
            <span
              className={`rounded-lg px-2.5 py-1.5 text-[11px] ${tone}`}
              key={`${index}-${skill}`}
            >
              {skill}
            </span>
          ))}
        </div>
      ) : (
        <p className="mt-2 text-[11px] text-slate-600">No items returned.</p>
      )}
    </div>
  );
}

function TechnicalSkillGroup({ items, editable, onSave }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save() {
    const skills = draft
      .split(",")
      .map((skill) => skill.trim())
      .filter(Boolean);
    if (skills.length > 50 || skills.some((skill) => skill.length > 80)) {
      setError("Use at most 50 skills, with no skill longer than 80 characters.");
      return;
    }
    if (new Set(skills.map((skill) => skill.toLocaleLowerCase())).size !== skills.length) {
      setError("Remove duplicate skills before saving.");
      return;
    }

    setSaving(true);
    setError("");
    try {
      await onSave(skills);
      setEditing(false);
    } catch {
      setError("Skills could not be saved. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-4">
      <div className="flex items-center justify-between gap-2">
        <h4 className="text-[11px] font-medium text-slate-400">
          Technical skills
        </h4>
        {editable && !editing && (
          <button
            className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-white/[0.07] px-2.5 text-[10px] text-slate-300 hover:bg-white/[0.04]"
            onClick={() => {
              setDraft((items || []).join(", "));
              setError("");
              setEditing(true);
            }}
            type="button"
          >
            <Pencil aria-hidden="true" size={12} />
            Review skills
          </button>
        )}
      </div>
      {editing ? (
        <>
          <label className="sr-only" htmlFor="technical-skill-draft">
            Technical skills, separated by commas
          </label>
          <textarea
            className="mt-3 min-h-24 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 py-2 text-xs leading-5 text-slate-200 outline-none focus:border-violet-400/50"
            id="technical-skill-draft"
            onChange={(event) => setDraft(event.target.value)}
            value={draft}
          />
          <p className="mt-1 text-[10px] text-slate-500">
            These reviewed skills are used for resume-based job matching.
          </p>
          {error && <p className="mt-2 text-[10px] text-rose-200" role="alert">{error}</p>}
          <div className="mt-3 flex gap-2">
            <button
              className="inline-flex min-h-8 items-center gap-1.5 rounded-lg bg-violet-500 px-2.5 text-[10px] font-medium text-white disabled:opacity-50"
              disabled={saving}
              onClick={() => void save()}
              type="button"
            >
              <Save aria-hidden="true" size={12} />
              {saving ? "Saving…" : "Save skills"}
            </button>
            <button
              className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-white/[0.07] px-2.5 text-[10px] text-slate-300"
              disabled={saving}
              onClick={() => setEditing(false)}
              type="button"
            >
              <X aria-hidden="true" size={12} />
              Cancel
            </button>
          </div>
        </>
      ) : (
        <div className="mt-3 flex flex-wrap gap-2">
          {Array.isArray(items) && items.length ? (
            items.map((skill, index) => (
              <span
                className="rounded-lg border border-violet-300/10 bg-violet-400/[0.08] px-2.5 py-1.5 text-[11px] text-violet-200"
                key={`${index}-${skill}`}
              >
                {skill}
              </span>
            ))
          ) : (
            <p className="text-[11px] text-slate-600">No items returned.</p>
          )}
        </div>
      )}
    </div>
  );
}

export default function ResumeAnalysisResults({
  analysis,
  analysisDate,
  resumeFileName,
  reportRef,
  canEditTechnicalSkills = false,
  onSaveTechnicalSkills,
}) {
  const [activeSection, setActiveSection] = useState("overview");

  useEffect(() => {
    const observed = sections
      .map(({ id }) => document.getElementById(id))
      .filter(Boolean);
    if (!("IntersectionObserver" in window) || !observed.length) return undefined;

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((left, right) => right.intersectionRatio - left.intersectionRatio);
        if (visible[0]) setActiveSection(visible[0].target.id);
      },
      { rootMargin: "-100px 0px -65% 0px", threshold: [0, 0.2, 0.5] },
    );
    observed.forEach((section) => observer.observe(section));
    return () => observer.disconnect();
  }, []);

  function navigateToSection(id) {
    setActiveSection(id);
    document.getElementById(id)?.scrollIntoView({
      behavior: "smooth",
      block: "start",
    });
  }

  return (
    <div className="mt-8" ref={reportRef}>
      <div className="mb-5 flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-violet-300">
            AI analysis
          </p>
          <h2 className="mt-1 text-xl font-semibold text-white">
            Analysis results
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            {resumeFileName} <span className="px-1 text-slate-700">·</span>{" "}
            Analyzed {analysisDate.toLocaleString()}
          </p>
        </div>
        <button
          className="no-print inline-flex min-h-10 items-center justify-center gap-2 self-start rounded-lg border border-white/[0.08] px-3.5 py-2 text-xs font-medium text-slate-300 transition hover:bg-white/[0.04] sm:self-auto"
          onClick={() => window.print()}
          type="button"
        >
          <Printer aria-hidden="true" size={14} />
          Print report
        </button>
      </div>

      <nav
        aria-label="Resume analysis sections"
        className="no-print sticky top-[68px] z-10 -mx-4 mb-5 overflow-x-auto border-y border-white/[0.06] bg-[#0b0b12]/95 px-4 py-2 backdrop-blur sm:-mx-7 sm:px-7 lg:-mx-10 lg:px-10"
      >
        <div className="flex min-w-max gap-1">
          {sections.map(({ id, label }) => (
            <button
              aria-current={activeSection === id ? "location" : undefined}
              className={`rounded-lg px-3 py-2 text-[11px] font-medium transition ${
                activeSection === id
                  ? "bg-violet-400/15 text-violet-200"
                  : "text-slate-500 hover:bg-white/[0.04] hover:text-slate-200"
              }`}
              key={id}
              onClick={() => navigateToSection(id)}
              type="button"
            >
              {label}
            </button>
          ))}
        </div>
      </nav>

      <div className="resume-print-report space-y-4">
        <header className="print-report-heading">
          <p>AI Career Assistant · Resume Analysis</p>
          <h1>{resumeFileName}</h1>
          <p>Analyzed {analysisDate.toLocaleString()}</p>
        </header>

        <AnalysisSection id="overview" title="Overview" icon={Target}>
          <div className="grid gap-4 md:grid-cols-2">
            <ScoreCard
              description="Overall resume assessment on the backend's 0–100 scale."
              label="Overall resume score"
              score={analysis.overall_score}
            />
            <ScoreCard
              description="Estimated compatibility based on the submitted resume content. This does not guarantee ATS acceptance."
              label="ATS compatibility"
              score={analysis.ats_compatibility}
              tone="emerald"
            />
          </div>
        </AnalysisSection>

        <AnalysisSection id="skills" title="Skills analysis" icon={Wrench}>
          <div className="grid gap-3 md:grid-cols-2">
            <TechnicalSkillGroup
              items={analysis.technical_skills}
              editable={canEditTechnicalSkills && Boolean(onSaveTechnicalSkills)}
              onSave={onSaveTechnicalSkills}
            />
            <SkillGroup
              items={analysis.soft_skills}
              title="Soft skills"
              tone="border border-blue-300/10 bg-blue-400/[0.08] text-blue-200"
            />
            <div className="md:col-span-2">
              <SkillGroup
                items={analysis.missing_skills}
                title="Potential missing skills"
                tone="border border-amber-300/10 bg-amber-400/[0.08] text-amber-100"
              />
            </div>
          </div>
        </AnalysisSection>

        <AnalysisSection
          id="education"
          title="Education"
          icon={GraduationCap}
        >
          <StringList
            emptyMessage="No education details were returned."
            items={analysis.education}
          />
        </AnalysisSection>

        <AnalysisSection
          id="experience"
          title="Work experience"
          icon={BriefcaseBusiness}
        >
          <StringList
            emptyMessage="No work experience details were returned."
            items={analysis.work_experience}
          />
        </AnalysisSection>

        <AnalysisSection id="projects" title="Projects" icon={ListChecks}>
          <StringList
            emptyMessage="No project details were returned."
            items={analysis.projects}
          />
        </AnalysisSection>

        <AnalysisSection id="strengths" title="Strengths" icon={Award}>
          <StringList
            emptyMessage="No strengths were returned."
            items={analysis.strengths}
          />
        </AnalysisSection>

        <AnalysisSection
          id="weaknesses"
          title="Weaknesses and gaps"
          icon={Lightbulb}
        >
          <div className="grid gap-5 md:grid-cols-2">
            <div>
              <h4 className="mb-3 text-[11px] font-medium text-slate-400">
                Areas to improve
              </h4>
              <StringList
                emptyMessage="No weaknesses were returned."
                items={analysis.weaknesses}
              />
            </div>
            <div>
              <h4 className="mb-3 text-[11px] font-medium text-slate-400">
                Potential skill gaps
              </h4>
              <StringList
                emptyMessage="No missing skills were returned."
                items={analysis.missing_skills}
              />
            </div>
          </div>
        </AnalysisSection>

        <AnalysisSection id="ats" title="ATS analysis" icon={ShieldCheck}>
          <div className="max-w-xl">
            <ScoreCard
              description="A model-generated estimate, not a guarantee of acceptance or ranking in any applicant tracking system."
              label="ATS compatibility"
              score={analysis.ats_compatibility}
              tone="emerald"
            />
          </div>
        </AnalysisSection>

        <AnalysisSection
          id="recommendations"
          title="Recommendations"
          icon={Sparkles}
        >
          <p className="mb-4 text-[11px] leading-5 text-slate-500">
            Suggestions are shown in the order returned by the analysis; no
            priority levels were supplied.
          </p>
          <StringList
            emptyMessage="No recommendations were returned."
            items={analysis.improvement_recommendations}
          />
        </AnalysisSection>

        <AnalysisSection id="roles" title="Suggested job roles" icon={Target}>
          {Array.isArray(analysis.suggested_job_roles) &&
          analysis.suggested_job_roles.length ? (
            <div className="flex flex-wrap gap-2">
              {analysis.suggested_job_roles.map((role, index) => (
                <span
                  className="rounded-lg border border-violet-300/10 bg-violet-400/[0.07] px-3 py-2 text-xs text-violet-100"
                  key={`${index}-${role}`}
                >
                  {role}
                </span>
              ))}
            </div>
          ) : (
            <p className="text-xs text-slate-500">
              No suggested roles were returned.
            </p>
          )}
        </AnalysisSection>

        <p className="flex items-start gap-2 px-1 text-[10px] leading-5 text-slate-600">
          <CheckCircle2
            aria-hidden="true"
            className="mt-0.5 shrink-0"
            size={13}
          />
          AI-generated feedback is informational. Review suggestions for
          accuracy; ATS compatibility scores do not guarantee an outcome.
        </p>
      </div>
    </div>
  );
}
