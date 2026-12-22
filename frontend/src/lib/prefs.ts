import type { Prefs } from "../types/api";

export const EMPTY_PREFS: Prefs = {
  role_categories: [], roles: [], job_types: [], workplace: [], country: "India", cities: [], min_stipend_inr_month: null,
  paid_only: false, company_size: [], company_funding: [], company_business_model: [], company_customers: [], hide_unconfirmed_open: false,
};

export const toggle = (list: string[], v: string): string[] => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

export function addUnique(list: string[], raw: string): string[] {
  const v = raw.trim().replace(/\s+/g, " ");
  return !v || list.some((x) => x.toLowerCase() === v.toLowerCase()) ? list : [...list, v];
}

/** Display only: INR per month -> per year. Never sent to the server; the filter uses the monthly amount. */
export const yearlyText = (perMonth: number | null): string =>
  perMonth ? `about ₹${(perMonth * 12).toLocaleString("en-IN")} a year` : "no minimum";

export const samePrefs = (a: Prefs, b: Prefs): boolean => JSON.stringify(a) === JSON.stringify(b);

/** True when nothing is set (every field is "no preference"). */
export const isEmptyPrefs = (p: Prefs): boolean => samePrefs({ ...p, country: "India" }, EMPTY_PREFS);
