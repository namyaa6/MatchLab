/** Availability quick picks. They only fill in the same availability month the profile already stores. */
export const QUICK_PICKS = ["Immediately", "15 days", "1 month", "2 months", "3 months", "3+ months"] as const;
export type QuickPick = (typeof QUICK_PICKS)[number];

const ym = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;

/** The earliest-start month for a pick, counted from `today`. "3+ months" means 4 months out (change it with the month box). */
export function quickPickMonth(pick: QuickPick, today: Date = new Date()): string {
  const d = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  switch (pick) {
    case "Immediately": break;
    case "15 days": d.setDate(d.getDate() + 15); break;
    case "1 month": d.setMonth(d.getMonth() + 1); break;
    case "2 months": d.setMonth(d.getMonth() + 2); break;
    case "3 months": d.setMonth(d.getMonth() + 3); break;
    case "3+ months": d.setMonth(d.getMonth() + 4); break;
  }
  return ym(d);
}

/** Which pick (if any) the current month matches. */
export const matchingPick = (month: string, today: Date = new Date()): QuickPick | null =>
  QUICK_PICKS.find((p) => quickPickMonth(p, today) === month) ?? null;
