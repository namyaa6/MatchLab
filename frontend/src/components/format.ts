import type { Constraint, Job } from "../types/api";

type Opt = { city: string | null; work_mode: string | null; region: string | null };

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function option(o: Opt): string {
  if (o.work_mode === "remote") return o.region ? `remote (${o.region})` : "remote";
  if (o.city) return o.work_mode === "onsite" ? `${o.city} (on-site)` : o.city;
  return o.work_mode ?? "any";
}

/** Readable text for an intent chip, e.g. "Location: remote (India)". Never prints raw JSON. */
export function chipText(c: Constraint): string {
  const v = c.value as any;
  switch (c.key) {
    case "location": return `Location: ${(v.any_of as Opt[]).map(option).join(" or ")}`;
    case "type": return `Type: ${v}`;
    case "pay": return `Pay: ${v}`;
    case "min_pay": {
      const cur = v.currency ?? "currency not stated";
      return `Minimum stipend: ${Number(v.amount).toLocaleString("en-IN")} ${cur}${v.period ? ` per ${v.period}` : ", period not stated"}`;
    }
    case "start_month": return `Job starts: ${v}`;
    case "available_from": return `You are available from: ${v}`;
    case "role_terms": return `Role terms: ${(v as string[]).join(", ")}`;
    default: return `${cap(c.key.replace(/_/g, " "))}: ${typeof v === "object" ? Object.values(v ?? {}).join(", ") : String(v)}`;
  }
}

/** Where the job is, in words. Remote jobs say so, with the region when the posting states one. */
export function placeText(j: Job): string {
  if (j.work_mode === "remote") return j.remote_region ? `Remote (${j.remote_region})` : "Remote (region not stated)";
  const where = j.location ?? "location not stated";
  return j.work_mode ? `${where} · ${j.work_mode}` : where;
}

/** "redacted_real · grad 2028": the name once, then the type only when it adds information. */
export function candidateLabel(c: { id: string; fixture_type: string; grad_year: number | null }): string {
  const kind = c.fixture_type === c.id ? "" : `${c.fixture_type}, `;
  return `${c.id} (${kind}grad ${c.grad_year ?? "not stated"})`;
}
