/** Friendly names for profiles. Display only: candidate ids and fixture content are unchanged. */
const NAMES: Record<string, string> = {
  redacted_real: "My resume (redacted)",
  synth_a: "Sample: AI/ML student",
  synth_b: "Sample: Full-stack student",
};
export const UPLOADED = "Uploaded resume";

export const profileName = (id: string): string => NAMES[id] ?? UPLOADED;

/** Labels for a whole dropdown. Several uploads would read the same, so they are numbered. */
export function profileOptions(cands: { id: string }[]): { id: string; label: string }[] {
  const uploads = cands.filter((c) => !(c.id in NAMES)).length;
  let n = 0;
  return cands.map((c) => ({ id: c.id, label: c.id in NAMES ? NAMES[c.id] : uploads > 1 ? `${UPLOADED} ${++n}` : UPLOADED }));
}
