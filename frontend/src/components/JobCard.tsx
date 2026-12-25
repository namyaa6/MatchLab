import type { Hit } from "../types/api";
import { cardSummary, SCORE_HELP, scoreLine } from "../lib/fit";
import { freshnessText, payText } from "../lib/job";
import { uniqueReasons, NOTE_ONLY } from "../lib/reasons";
import { placeText } from "./format";
import { Badge, Btn } from "./ui";

const TONE: Record<string, "ok" | "warn" | "neutral"> = { Strong: "ok", Good: "ok", Fair: "warn", Limited: "warn" };

export default function JobCard({ hit, kind, onOpen }: { hit: Hit; kind: "match" | "check"; onOpen: (matchId: string) => void }) {
  const { job: j, record: r } = hit;
  const why = kind === "check" ? uniqueReasons(hit.verify.filter((c) => !NOTE_ONLY.has(c))) : [];
  return (
    <article className="card space-y-2">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-xl leading-snug">{j.title}</h3>
          <p className="muted text-sm">{j.company} · {placeText(j)} · {payText(j)}</p>
        </div>
        <div className="text-right">
          <Badge tone={TONE[r.fit_label] ?? "neutral"}>{r.fit_label}</Badge>
          {scoreLine(r) && <p className="muted mt-1 text-xs" title={SCORE_HELP}>{scoreLine(r)}</p>}
        </div>
      </div>
      {kind === "check" && why.length > 0 && (
        <div className="rounded-xl bg-warn-bg px-3 py-2 text-sm text-warn">
          <p className="font-medium">Needs a check</p>
          <ul className="list-disc pl-5">{why.map((w) => <li key={w}>{w}</li>)}</ul>
        </div>
      )}
      <p className="text-sm">{cardSummary(r)}</p>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {r.limited_requirement_info && <Badge tone="warn">Few requirements listed</Badge>}
        {j.eligible_grad_years.length > 0 && <span className="chip">Graduation year: {j.eligible_grad_years.join(", ")}</span>}
        <span className="muted">{freshnessText(j)}</span>
        {j.fixture_type === "synthetic" && <span className="chip">Sample posting</span>}
      </div>
      <Btn small onClick={() => onOpen(r.id)} aria-label={`View details for ${j.title} at ${j.company}`}>View details</Btn>
    </article>
  );
}
