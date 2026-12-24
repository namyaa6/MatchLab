import type { Constraint } from "../types/api";
import { displayName } from "./display";

export type Opt = { city: string | null; work_mode: string | null; region: string | null };
const TYPE_NAMES: Record<string, string> = { internship: "internship", full_time: "full-time", contract: "contract" };
const COMPANY_GROUP: Record<string, string> = { size: "size", funding: "funding", business_model: "business model", customers: "customers" };
const COMPANY_VALUE: Record<string, string> = {
  startup: "Startup", small: "Small", mid_size: "Mid-size", large: "Large", early_stage: "Early stage", growth: "Growth", late_stage: "Late stage",
  other_funded: "Other funded", product: "Product", services: "Services", gcc: "Global capability centre", staffing: "Staffing",
  marketplace: "Marketplace", hybrid: "Hybrid", b2b: "B2B", b2c: "B2C", both: "Both",
};
const companyText = (v: Record<string, string[]>) =>
  Object.entries(v).map(([g, xs]) => `${COMPANY_GROUP[g] ?? g}: ${xs.map((x) => COMPANY_VALUE[x] ?? x).join(" or ")}`).join("; ");
const CUR: Record<string, string> = { INR: "₹", USD: "$" };

export function chipLabel(c: Constraint): string {
  const v = c.value as any;
  const loc = (o: Opt) => (o.work_mode === "remote" ? (o.region ? `remote (${o.region})` : "remote") : o.city ? (o.work_mode === "onsite" ? `${o.city} (on-site)` : o.city) : "anywhere");
  switch (c.key) {
    case "type": return `Type: ${String(v).replace("_", "-")}`;
    case "types": return `Job type: ${(v as string[]).map((t) => TYPE_NAMES[t] ?? t).join(" or ")}`;
    case "company": return `Company: ${companyText(v)}`;
    case "open_only": return "Only roles confirmed open";
    case "pay": return "Pay: paid";
    case "min_pay": return `Minimum stipend: ${CUR[v.currency] ?? (v.currency ? v.currency + " " : "")}${Number(v.amount).toLocaleString("en-IN")}${v.period ? ` per ${v.period}` : ""}${v.currency ? "" : " (currency not stated)"}`;
    case "location": return `Location: ${(v.any_of as Opt[]).map(loc).join(" or ")}`;
    case "start_month": return `Starts in: ${v}`;
    case "available_from": return `You can start from: ${v}`;
    case "role_terms": return `Role words: ${(v as string[]).map(displayName).join(", ")}`;
    default: return String(c.key);
  }
}

/** One plain sentence on what the chip DOES. `confirmed` changes the tense: suggested chips do nothing yet. */
export function chipEffect(c: Constraint): string {
  const v = c.value as any;
  let e: string;
  switch (c.key) {
    case "type": e = v === "internship" ? "Only shows internships." : `Only shows ${String(v).replace("_", "-")} roles.`; break;
    case "types": e = `Only shows ${(v as string[]).map((t) => TYPE_NAMES[t] ?? t).join(" or ")} roles. Roles that don't say their type go to “Needs a check”.`; break;
    case "company": e = "Only shows companies that match. Companies we have no details for go to “Needs a check”; they are never ruled out for that."; break;
    case "open_only": e = "Hides roles we could not confirm are still open. Closed roles are always hidden."; break;
    case "pay": e = "Only shows paid roles. Roles that don't say whether they pay go to “Needs a check”."; break;
    case "min_pay": e = `Rules out roles that pay less than this. Stipends in another currency or period go to “Needs a check”; MatchLab never converts.`; break;
    case "location": {
      const opts = v.any_of as Opt[];
      const remote = opts.find((o) => o.work_mode === "remote");
      const city = opts.find((o) => o.city);
      e = city && remote ? `Shows roles in ${city.city}, or remote${remote.region ? ` roles open to ${remote.region}` : ""}.`
        : remote ? `Only shows remote roles${remote.region ? ` open to ${remote.region}` : ""}. Remote roles that don't name a region go to “Needs a check”.`
        : `Only shows roles in ${city?.city}.`;
      break;
    }
    case "start_month": e = `Only shows roles that start in ${v}. Roles with no start date go to “Needs a check”.`; break;
    case "available_from": e = `Rules out roles that start before ${v}. Roles with no start date still show.`; break;
    case "role_terms": return "Used only to rank roles by how closely they match these words. It never hides a role.";
    default: e = "";
  }
  return c.confirmed_by_user ? e : `Not applied yet. If you confirm it: ${e.charAt(0).toLowerCase()}${e.slice(1)}`;
}

// ---- location editing: the form fields <-> the any_of value
export interface LocationFields { city: string; remote: boolean; region: string; onsite: boolean }

export function locationFields(value: any): LocationFields {
  const opts: Opt[] = value?.any_of ?? [];
  const city = opts.find((o) => o.city);
  const remote = opts.find((o) => o.work_mode === "remote");
  return { city: city?.city ?? "", onsite: city?.work_mode === "onsite", remote: !!remote, region: remote?.region ?? "" };
}

export function locationValue(f: LocationFields): { any_of: Opt[] } | null {
  const any_of: Opt[] = [];
  if (f.city.trim()) any_of.push({ city: f.city.trim(), work_mode: f.onsite ? "onsite" : null, region: null });
  if (f.remote) any_of.push({ city: null, work_mode: "remote", region: f.region.trim() || null });
  return any_of.length ? { any_of } : null;
}

export const withConfirmed = (c: Constraint, confirmed: boolean): Constraint => ({ ...c, confirmed_by_user: confirmed });
export const confirmAll = (hard: Constraint[]): Constraint[] => hard.map((c) => withConfirmed(c, true));
export const countSuggested = (hard: Constraint[]): number => hard.filter((c) => !c.confirmed_by_user).length;

/** Marked when a chip was suggested from the user's saved search preferences. */
export const fromProfile = (c: Constraint): boolean => c.source === "profile";

/** Plain-words remarks the server returns about the search text (for example conflicting words). Empty when there are none. */
export function intentNotes(intent: { notes?: string[] } | null | undefined): string[] {
  return (intent?.notes ?? []).filter((n) => n.trim() !== "");
}
