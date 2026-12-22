import type { GapItem } from "../types/api";
import { displayList } from "./display";

/** One plain line per skill gap (replaces the repeated lowercase "react: unknown, ..." text). */
export function gapLine(g: GapItem): string {
  if (g.state === "missing") return "You told us you don't have this.";
  if (g.state === "partial") return g.matched_via ? `Only a related skill is evidenced: ${displayList([g.matched_via])}.` : "Only a related skill is evidenced.";
  return "Nothing in your profile shows this yet.";
}
