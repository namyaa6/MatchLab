import type { RequirementMatch, ReqState } from "../types/api";

const STYLE: Record<ReqState, string> = {
  supported: "bg-emerald-100 text-emerald-800 border-emerald-300",
  partial: "bg-amber-100 text-amber-800 border-amber-300",
  missing: "bg-red-100 text-red-800 border-red-300",
  unknown: "bg-slate-100 text-slate-600 border-slate-300",
};

export default function RequirementChips({ matches }: { matches: RequirementMatch[] }) {
  return (
    <ul className="mt-3 space-y-2">
      {matches.map((m) => {
        const name = m.group_members.length ? `any of: ${m.group_members.join(" / ")}` : m.requirement_id;
        return (
          <li key={m.category + m.requirement_id} className="text-sm">
            <span className={`inline-block rounded border px-2 py-0.5 ${STYLE[m.state]}`}>
              {name} · {m.state}{m.matched_via ? ` (via ${m.matched_via})` : ""}
            </span>
            <span className="ml-2 text-xs text-slate-500">{m.category}</span>
            {m.state === "supported" && m.still_supported_by.length > 0 && (
              <p className="ml-3 mt-1 text-xs text-amber-700">
                Still shown as supported by {m.still_supported_by.join(" and ")}. Use 'I don't have this' to exclude it.
              </p>
            )}
            {m.snippets.slice(0, 2).map((s, i) => (
              <p key={i} className="ml-3 mt-1 border-l-2 border-slate-200 pl-2 text-xs text-slate-600">{s}</p>
            ))}
          </li>
        );
      })}
    </ul>
  );
}
