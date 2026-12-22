import { useEffect, useState } from "react";
import { getGaps } from "../api/client";
import CandidatePicker from "../components/CandidatePicker";
import type { GapItem, Gaps as GapsT } from "../types/api";

function Item({ g, n }: { g: GapItem; n: number }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="rounded border border-slate-200 bg-white p-3 text-sm">
      <div className="flex items-baseline justify-between gap-3">
        <b>{g.label}</b>
        <span className="text-xs text-slate-500">
          required in {g.required_count} of {n} roles{g.preferred_count > 0 && ` · preferred in ${g.preferred_count} of ${n}`}
        </span>
      </div>
      <p className="text-xs text-slate-600">{g.explanation}</p>
      <button className="text-xs text-indigo-600 hover:underline" onClick={() => setOpen(!open)}>{open ? "Hide roles" : "Show roles"}</button>
      {open && (
        <ul className="mt-1 list-disc pl-5 text-xs text-slate-700">
          {g.required_in.map((r) => <li key={"r" + r.job_id}>{r.title} · {r.company} <span className="text-slate-400">(required)</span></li>)}
          {g.preferred_in.map((r) => <li key={"p" + r.job_id}>{r.title} · {r.company} <span className="text-slate-400">(preferred)</span></li>)}
        </ul>
      )}
    </li>
  );
}

function Section({ title, hint, items, n }: { title: string; hint: string; items: GapItem[]; n: number }) {
  return (
    <section className="space-y-2">
      <h2 className="text-lg font-semibold">{title} ({items.length})</h2>
      <p className="text-xs text-slate-500">{hint}</p>
      {items.length === 0 ? <p className="text-sm text-slate-400">None.</p> : <ul className="space-y-2">{items.map((g) => <Item key={g.id} g={g} n={n} />)}</ul>}
    </section>
  );
}

export default function Gaps({ cand, setCand }: { cand: string; setCand: (id: string) => void }) {
  const [g, setG] = useState<GapsT | null | undefined>(undefined);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!cand) return;
    setG(undefined); setErr(null);
    getGaps(cand).then(setG).catch((e) => setErr(String(e)));
  }, [cand]);

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3"><h1 className="text-2xl font-bold">Skill gaps</h1><CandidatePicker value={cand} onChange={setCand} /></div>
      {err && <p className="rounded bg-red-50 p-3 text-sm text-red-700">{err}</p>}
      {g === null && <p className="text-slate-500">No current search for this profile. Run a search on Discover first; gaps are computed for that search.</p>}
      {g && (
        <>
          <p className="rounded border border-slate-200 bg-slate-50 p-3 text-sm">
            Based on <b>{g.denominator}</b> eligible roles for your current search · profile revision {g.candidate_revision} · {g.supported_count} of {g.requirement_count} distinct requirements are supported by your evidence.
            {g.insufficient_information_roles > 0 && ` ${g.insufficient_information_roles} role(s) list no required skills and add nothing here.`}
            <span className="block text-xs text-slate-500">{g.scope}</span>
          </p>
          <Section title="Confirmed missing" hint="Skills you told us you do not have." items={g.missing_confirmed} n={g.denominator} />
          <Section title="Not evidenced yet (unknown)" hint="No evidence in your profile. This does NOT mean you lack the skill: add it, or accept it in your profile, if you have it." items={g.unknown} n={g.denominator} />
          <Section title="Partial" hint="Only a related skill is evidenced (see related_skills.json)." items={g.partial} n={g.denominator} />
        </>
      )}
    </div>
  );
}
