const styles = {
  Interview: "bg-violet-400/10 text-violet-300 ring-violet-400/15",
  Applied: "bg-blue-400/10 text-blue-300 ring-blue-400/15",
  Review: "bg-amber-400/10 text-amber-300 ring-amber-400/15",
  Offer: "bg-emerald-400/10 text-emerald-300 ring-emerald-400/15",
  Rejected: "bg-rose-400/10 text-rose-300 ring-rose-400/15",
};

export default function StatusBadge({ status }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-1 text-[10px] font-medium ring-1 ring-inset ${
        styles[status] || "bg-slate-400/10 text-slate-300 ring-slate-400/15"
      }`}
    >
      {status}
    </span>
  );
}
