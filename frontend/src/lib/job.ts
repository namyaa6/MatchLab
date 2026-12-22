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

export function freshnessText(j: Job): string {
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
