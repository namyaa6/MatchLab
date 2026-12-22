import { useEffect, useState } from "react";
import { getGaps } from "../api/client";
import CandidatePicker from "../components/CandidatePicker";
import { Empty, ErrorBox, Heading, Loading, Section } from "../components/ui";
import { displayName } from "../lib/display";
import { gapLine } from "../lib/gaps";
import type { GapItem, Gaps as GapsT } from "../types/api";

const label = (g: GapItem) => g.kind === "any_of" ? "Any one of: " + g.members.map(displayName).join(", ") : displayName(g.label);

function Item({ g, n }: { g: GapItem; n: number }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="card space-y-1 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <b>{label(g)}</b>
        <span className="muted text-xs">required in {g.required_count} of {n} roles{g.preferred_count > 0 && ` · preferred in ${g.preferred_count} of ${n}`}</span>
      </div>
      <p className="muted">{gapLine(g)}</p>
      <button className="link-btn text-xs" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide roles" : "Show roles"}</button>
      {open && (
        <ul className="list-disc pl-5 text-xs">
          {g.required_in.map((r) => <li key={"r" + r.job_id}>{r.title} · {r.company} <span className="muted">(required)</span></li>)}
          {g.preferred_in.map((r) => <li key={"p" + r.job_id}>{r.title} · {r.company} <span className="muted">(preferred)</span></li>)}
        </ul>
      )}
    </li>
  );
}

function Group({ title, hint, items, n }: { title: string; hint: string; items: GapItem[]; n: number }) {
  return (
    <Section title={title} count={items.length} hint={hint}>
      {items.length === 0 ? <p className="muted text-sm">None.</p> : <ul className="space-y-3">{items.map((g) => <Item key={g.id} g={g} n={n} />)}</ul>}
    </Section>
  );
}

export default function Gaps({ cand, setCand, refreshKey }: { cand: string; setCand: (id: string) => void; refreshKey: number }) {
  const [g, setG] = useState<GapsT | null | undefined>(undefined);
  const [err, setErr] = useState<unknown>(null);
  const load = () => { setG(undefined); setErr(null); getGaps(cand).then(setG).catch(setErr); };
  useEffect(() => { if (cand) load(); }, [cand, refreshKey]);   // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="space-y-8">
      <div className="space-y-3">
        <Heading before="Where your profile has" em="gaps" />
        <p className="muted max-w-2xl">Skills the roles you matched ask for that your profile does not show yet. A gap is not a verdict: “not evidenced” only means we found no proof.</p>
        <CandidatePicker value={cand} onChange={setCand} />
      </div>
      {err !== null && <ErrorBox error={err} onRetry={load} />}
      {g === undefined && err === null && <Loading label="Working out your gaps…" />}
      {g === null && <Empty title="No search to base this on yet">Run a search on the Discover page first. Gaps are worked out from the roles it matched.</Empty>}
      {g && (
        <>
          <div className="band space-y-1 text-sm">
            <p>Based on <b>{g.denominator}</b> matching roles from your current search. <b>{g.supported_count}</b> of <b>{g.requirement_count}</b> distinct requirements are backed by your evidence.</p>
            {g.insufficient_information_roles > 0 && <p>{g.insufficient_information_roles} role(s) list no required skills and add nothing here.</p>}
            <p className="muted">{g.scope}</p>
            <details className="muted text-xs"><summary className="cursor-pointer">Advanced</summary><p className="mt-1">Profile revision {g.candidate_revision}</p></details>
          </div>
          <Group title="Confirmed missing" hint="Skills you told us you do not have." items={g.missing_confirmed} n={g.denominator} />
          <Group title="Not evidenced yet" hint="No evidence in your profile. This does not mean you lack the skill: add it, or accept it on the Profile page, if you have it." items={g.unknown} n={g.denominator} />
          <Group title="Partly covered" hint="Only a related skill is evidenced." items={g.partial} n={g.denominator} />
        </>
      )}
    </div>
  );
}
