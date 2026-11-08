export default function ProgressBar({ value, color = "violet", className = "" }) {
  const colors = {
    violet: "bg-gradient-to-r from-violet-500 to-fuchsia-400",
    blue: "bg-gradient-to-r from-blue-500 to-cyan-400",
    emerald: "bg-gradient-to-r from-emerald-500 to-teal-300",
    amber: "bg-gradient-to-r from-amber-500 to-orange-300",
  };

  return (
    <div
      aria-label={`${value}% complete`}
      aria-valuemax="100"
      aria-valuemin="0"
      aria-valuenow={value}
      className={`h-1.5 overflow-hidden rounded-full bg-white/[0.07] ${className}`}
      role="progressbar"
    >
      <div
        className={`h-full rounded-full transition-all ${colors[color]}`}
        style={{ width: `${value}%` }}
      />
    </div>
  );
}
