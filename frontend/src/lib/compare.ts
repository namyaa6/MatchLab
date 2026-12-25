import type { CompareView } from "../types/api";

export const changeLines = (lines: string[]): string[] => (lines.length ? lines : ["No changes."]);
/** How many changes the comparison lists (a section with only "No changes." counts as none). */
export const changeCount = (v: CompareView): number => v.sections.reduce((n, s) => n + s.lines.filter((l) => l !== "No changes.").length, 0);
