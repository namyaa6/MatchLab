import { useState } from "react";
import type { Hit } from "../types/api";
import RequirementChips from "./RequirementChips";

const pct = (x: number | null) => (x == null ? "—" : x.toFixed(2));

function pay(h: Hit): string {
  const j = h.job;
  if (j.pay_status === "paid" && j.pay_min != null) {
    const range = j.pay_max && j.pay_max !== j.pay_min ? `${j.pay_min}–${j.pay_max}` : `${j.pay_min}`;
    return `${range} ${j.currency ?? ""}${j.period ? ` / ${j.period}` : ""}`.trim();
  }
  return `pay: ${j.pay_status.replace(/_/g, " ")}`;
}

export default function JobCard({ hit }: { hit: Hit }) {
  const [open, setOpen] = useState(false);
  const { job: j, record: r } = hit;
  const insufficient = r.fit_label === "Insufficient information";
  return (
    <article className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h3 className="font-semibold">{j.title} <span className="font-normal text-slate-500">· {j.company}</span></h3>
          <p className="text-sm text-slate-600">
            {j.type} · {j.work_mode ?? "mode not stated"} · {j.location ?? "location not stated"} · {pay(hit)}
          </p>
          <p className="text-xs text-slate-500">
            {j.fixture_type} · freshness: {j.verification_status.replace(/_/g, " ")}{j.checked_at ? ` (checked ${j.checked_at.slice(0, 10)})` : " (never checked)"}{j.check_stale ? " · check older than TTL" : ""}
            {" · "}grad year: {j.eligible_grad_years.length ? j.eligible_grad_years.join(", ") : "not stated"}
          </p>
        </div>
        <div className="text-right">
          <div className={`rounded px-2 py-1 text-sm font-medium ${insufficient ? "bg-slate-200" : "bg-indigo-100 text-indigo-800"}`}>{r.fit_label}</div>
          <div className="mt-1 text-xs text-slate-500">score {pct(r.score)} · fit {pct(r.fit)}</div>
        </div>
      </div>
      <div className="mt-2 flex flex-wrap gap-2 text-xs">
        {r.limited_requirement_info && <span className="rounded bg-amber-50 px-2 py-0.5 text-amber-700 ring-1 ring-amber-200">limited requirement info</span>}
        {r.unknown_coverage != null && <span className="rounded bg-slate-50 px-2 py-0.5 text-slate-600 ring-1 ring-slate-200">unknown {Math.round(r.unknown_coverage * 100)}%</span>}
        <span className="text-slate-400">BM25 #{hit.bm25_rank ?? "–"} · semantic #{hit.semantic_rank ?? "–"}</span>
        {hit.verify.map((v) => <span key={v} className="rounded bg-orange-50 px-2 py-0.5 text-orange-700 ring-1 ring-orange-200">verify: {v}</span>)}
      </div>
      {j.apply_url && (
        <p className="mt-1 text-xs">
          <a className="text-indigo-600 hover:underline" href={j.apply_url} target="_blank" rel="noreferrer">
            {j.official_link_status === "confirmed" ? "Official posting" : "Source posting"}
          </a>
          <span className="text-slate-400"> · {j.official_link_status === "confirmed" ? "official link confirmed as the same role" : j.official_link_status === "mismatch" ? "official link does not match this role, not used" : "official link not confirmed"}</span>
        </p>
      )}
      {insufficient && <p className="mt-2 text-sm text-slate-600">No required skills could be extracted from this posting, so no score is given.</p>}
      <button className="mt-2 text-sm text-indigo-600 hover:underline" onClick={() => setOpen(!open)}>
        {open ? "Hide evidence" : "Show evidence"}
      </button>
      {open && (
        <>
          <RequirementChips matches={r.requirement_matches} />
          <p className="mt-3 whitespace-pre-line text-xs text-slate-500">{hit.explanation}</p>
          {hit.notes.length > 0 && <p className="mt-1 text-xs text-slate-500">{hit.notes.join(" · ")}</p>}
        </>
      )}
    </article>
  );
}
