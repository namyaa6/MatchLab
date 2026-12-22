import type { Constraint } from "../types/api";

/** Identity of a chip's value, used to tell "unchanged" from "changed" and to remember dismissed chips. */
export const chipSig = (c: Constraint): string => `${c.key}:${JSON.stringify(c.value)}`;
const isProfile = (c: Constraint) => c.source === "profile";

export interface SyncResult { chips: Constraint[]; changed: boolean }

/**
 * Bring the chips that came from the saved preferences up to date, leaving every other chip alone.
 *  - `current`: the chips on screen. Chips the user typed, parsed from the search or edited (source not "profile") are kept as they are.
 *  - `fresh`: the profile chips the server returned just now (already Confirmed, and already without any kind the search text sets).
 *  - unchanged profile chip -> the on-screen one stays (keeps Confirmed or Unconfirmed); changed -> replaced in place; new -> added; gone -> removed.
 *  - a non-profile chip of the same key wins over a profile chip (search text overrides a saved preference).
 *  - `dismissed`: signatures of profile chips the user removed; they do not come back until the saved value changes.
 */
export function syncProfileChips(current: Constraint[], fresh: Constraint[], dismissed: string[] = []): SyncResult {
  const own = current.filter((c) => !isProfile(c));
  const ownKeys = new Set(own.map((c) => c.key));
  const prev = current.filter(isProfile);
  const profile: Constraint[] = [];
  for (const f of fresh.filter(isProfile)) {
    if (ownKeys.has(f.key) || dismissed.includes(chipSig(f))) continue;
    const same = prev.find((p) => chipSig(p) === chipSig(f));
    profile.push(same ?? f);
  }
  const chips = [...own, ...profile];
  const changed = chips.length !== current.length || chips.some((c, i) => c !== current[i]);
  return { chips, changed };
}

/** The chips that actually filter, as shown in the "Applied filters" line. */
export const appliedChips = (hard: Constraint[]): Constraint[] => hard.filter((c) => c.confirmed_by_user);
