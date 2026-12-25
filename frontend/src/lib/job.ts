import type { Job } from "../types/api";

export function payText(j: Job): string {
  if (j.pay_status === "paid" && j.pay_min != null) {
    const range = j.pay_max && j.pay_max !== j.pay_min ? `${j.pay_min.toLocaleString("en-IN")}–${j.pay_max.toLocaleString("en-IN")}` : j.pay_min.toLocaleString("en-IN");
    return `Paid: ${range} ${j.currency ?? "(currency not stated)"}${j.period ? ` per ${j.period}` : ""}`;
  }
  if (j.pay_status === "paid") return "Paid (amount not stated)";
  if (j.pay_status === "unpaid") return "Unpaid";
  return "Pay not stated";
}

/** A link a person can actually open. Sample postings carry a reserved ".invalid" address that never goes anywhere. */
export const usableUrl = (u: string | null | undefined): boolean => !!u && /^https?:\/\//i.test(u) && !/^https?:\/\/[^/]*\.invalid(?:[:/]|$)/i.test(u);
export const hasRealLink = (j: Job): boolean => usableUrl(j.official_url) || usableUrl(j.apply_url) || usableUrl(j.source_url);

export function freshnessText(j: Job): string {
  // A check is a look at a page. With no real page there was nothing to look at, so no "checked and open" is shown.
  if (!hasRealLink(j) && ["verified_active", "verified_closed", "unknown", "check_error"].includes(j.verification_status))
    return "Not checked: there is no real posting page for this role (sample posting)";
  const when = j.checked_at ? ` on ${j.checked_at.slice(0, 10)}` : "";
  const base: Record<string, string> = {
    verified_active: `Checked and open${when}`, verified_closed: `Closed${when}`, expired: "The application deadline has passed",
    unknown: j.checked_at ? `Not confirmed to be open (last looked${when})` : "Never checked, so we can't say it is open", check_error: `The last check failed${when}`,
  };
  const s = base[j.verification_status] ?? "Freshness unknown";
  return j.check_stale && j.verification_status !== "verified_closed" && j.verification_status !== "expired" ? `${s}. The last check is older than 24 hours.` : s;
}

/** "Apply on official site" only for a confirmed official link on a role that was checked and is open. */
export const canApplyOfficially = (j: Job): boolean =>
  j.official_link_status === "confirmed" && j.verification_status === "verified_active" && !!j.apply_url;

export function linkNote(j: Job): string {
  switch (j.official_link_status) {
    case "confirmed": return j.verification_status === "verified_active" ? "The official link was checked and names this exact role." : "The official link names this role, but the posting isn't confirmed open.";
    case "mismatch": return "The company page we found is for a different role, so it is not used.";
    case "unconfirmed": return "An official link was given but not confirmed to be the same role, so it is not used.";
    default: return "No official company link is known for this role.";
  }
}

export type SourceLink = { kind: "official" | "company_page" | "original" | "none"; url: string | null; label: string };
/** Which link to show in "Source", and what to call it. Never a link that isn't in the data. */
export function sourceLink(j: Job): SourceLink {
  if (canApplyOfficially(j)) return { kind: "official", url: j.apply_url, label: "Apply on official site" };
  if (j.official_link_status !== "mismatch" && usableUrl(j.official_url)) return { kind: "company_page", url: j.official_url, label: "Company page (not confirmed to be open)" };
  const src = usableUrl(j.source_url) ? j.source_url : usableUrl(j.apply_url) && j.apply_url !== j.official_url ? j.apply_url : null;
  if (src) return { kind: "original", url: src, label: "Original source (not the company's own site)" };
  return { kind: "none", url: null, label: "No link available" };
}
