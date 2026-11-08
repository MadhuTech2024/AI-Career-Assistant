import { ArrowDownRight, ArrowUpRight } from "lucide-react";

export default function StatCard({
  label,
  value,
  change,
  icon: Icon,
  tone = "violet",
  trend = "up",
}) {
  const tones = {
    violet: "bg-violet-400/10 text-violet-300",
    blue: "bg-blue-400/10 text-blue-300",
    emerald: "bg-emerald-400/10 text-emerald-300",
    amber: "bg-amber-400/10 text-amber-300",
  };
  const TrendIcon = trend === "down" ? ArrowDownRight : ArrowUpRight;

  return (
    <article className="surface-card min-w-0 p-4 transition-colors hover:border-white/[0.12] sm:p-5">
      <div className="flex items-start justify-between">
        <p className="text-xs font-medium text-slate-400">{label}</p>
        <span className={`flex size-9 items-center justify-center rounded-xl ${tones[tone]}`}>
          <Icon aria-hidden="true" size={17} />
        </span>
      </div>
      <div className="mt-5 flex items-end justify-between gap-2">
        <p className="text-2xl font-semibold tabular-nums tracking-tight text-white">{value}</p>
        {change != null && (
          <span className="inline-flex items-center gap-0.5 rounded-md bg-emerald-400/[0.08] px-1.5 py-1 text-[10px] font-medium text-emerald-300">
            <TrendIcon aria-hidden="true" size={12} />
            {change}
          </span>
        )}
      </div>
      {change != null && <p className="mt-1 text-[10px] text-slate-600">vs. last month</p>}
    </article>
  );
}
