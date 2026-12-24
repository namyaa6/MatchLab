import type { DBullet, DItem, DSection, ResumeDraft } from "../types/api";

const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x));

// ---------------------------------------------------------------- page estimate (A4, same layout constants as the export)
const PAGE_H = 842 - 56;
const CHARS = 112;            // characters per bullet line at 9.5pt
export function estimatePages(d: ResumeDraft): number {
  let y = (d.header.name.trim() ? 34 : 0) + ([d.header.email, d.header.phone, ...d.header.links].some((x) => x.trim()) ? 16 : 0);
  for (const s of d.sections) {
    if (!s.items.some((i) => i.heading || i.sub || i.bullets.some((b) => b.text.trim()))) continue;
    y += 8 + 13 + 6;
    for (const i of s.items) {
      if (i.heading || i.sub) y += 14;
      if (i.skills_used.some((x) => x.trim())) y += 11;
      for (const b of i.bullets) if (b.text.trim()) y += Math.max(1, Math.ceil(b.text.length / (s.kind === "skills" ? CHARS + 6 : CHARS - 4))) * 12.5;
      y += 3;
    }
  }
  return Math.max(1, Math.ceil(y / PAGE_H));
}

export interface PageWarning { level: "ok" | "soft" | "hard"; text: string }
export function pageWarning(pages: number): PageWarning {
  if (pages > 2) return { level: "hard", text: `About ${pages} pages. That is too long for most applications: remove or shorten sections to get closer to one or two pages.` };
  if (pages > 1) return { level: "soft", text: "About 2 pages. Most internship applications expect one page; trim if you can." };
  return { level: "ok", text: "Fits on one page." };
}

// ---------------------------------------------------------------- change markers and resets
const sameBullet = (a: DBullet, b?: DBullet) => !!b && a.text === b.text;

export function bulletState(b: DBullet, base: DItem | undefined): "same" | "edited" | "added" {
  const o = base?.bullets.find((x) => x.id === b.id);
  return !o ? "added" : sameBullet(b, o) ? "same" : "edited";
}

export function itemEdited(i: DItem, base: DItem | undefined): boolean {
  return !!base && (i.heading !== base.heading || i.sub !== base.sub || i.skills_used.join("|") !== base.skills_used.join("|"));
}

export function sectionEdited(s: DSection, base: DSection | undefined): boolean {
  return !base || JSON.stringify(s) !== JSON.stringify(base);
}

export const isDirty = (draft: ResumeDraft, saved: ResumeDraft | null): boolean => !saved || JSON.stringify(draft) !== JSON.stringify(saved);

/** Reset one section to the built version. A section added by the user has no built version, so it is removed. */
export function resetSection(d: ResumeDraft, base: ResumeDraft, id: string): ResumeDraft {
  const orig = base.sections.find((s) => s.id === id);
  const sections = orig ? d.sections.map((s) => (s.id === id ? clone(orig) : s)) : d.sections.filter((s) => s.id !== id);
  return { ...d, sections };
}
export const resetAll = (d: ResumeDraft, base: ResumeDraft): ResumeDraft => ({ ...clone(base), header: { ...d.header, tagline: base.header.tagline } });   // the contact header is yours; the tailored tagline is part of the build

// ---------------------------------------------------------------- editing
export function move<T>(list: T[], i: number, by: -1 | 1): T[] {
  const j = i + by;
  if (j < 0 || j >= list.length) return list;
  const out = [...list]; [out[i], out[j]] = [out[j], out[i]];
  return out;
}
const mapSection = (d: ResumeDraft, sid: string, f: (s: DSection) => DSection): ResumeDraft => ({ ...d, sections: d.sections.map((s) => (s.id === sid ? f(s) : s)) });
const mapItem = (d: ResumeDraft, sid: string, iid: string, f: (i: DItem) => DItem) => mapSection(d, sid, (s) => ({ ...s, items: s.items.map((i) => (i.id === iid ? f(i) : i)) }));

export const setBulletText = (d: ResumeDraft, sid: string, iid: string, bid: string, text: string) =>
  mapItem(d, sid, iid, (i) => ({ ...i, bullets: i.bullets.map((b) => (b.id === bid ? { ...b, text } : b)) }));
export const setItemField = (d: ResumeDraft, sid: string, iid: string, field: "heading" | "sub", v: string) => mapItem(d, sid, iid, (i) => ({ ...i, [field]: v }));
/** "Skills used" is typed as comma-separated text; only the entry's own skills pass the check on save. */
export const setSkillsUsed = (d: ResumeDraft, sid: string, iid: string, text: string) => mapItem(d, sid, iid, (i) => ({ ...i, skills_used: text.split(",").map((x) => x.trimStart()) }));
export const moveBullet = (d: ResumeDraft, sid: string, iid: string, bid: string, by: -1 | 1) =>
  mapItem(d, sid, iid, (i) => ({ ...i, bullets: move(i.bullets, i.bullets.findIndex((b) => b.id === bid), by) }));
export const removeBullet = (d: ResumeDraft, sid: string, iid: string, bid: string) => mapItem(d, sid, iid, (i) => ({ ...i, bullets: i.bullets.filter((b) => b.id !== bid) }));
export const addBullet = (d: ResumeDraft, sid: string, iid: string, id: string) =>
  mapItem(d, sid, iid, (i) => ({ ...i, bullets: [...i.bullets, { id, text: "", source_id: null, bold: [] }] }));
export const moveItem = (d: ResumeDraft, sid: string, iid: string, by: -1 | 1) =>
  mapSection(d, sid, (s) => ({ ...s, items: move(s.items, s.items.findIndex((i) => i.id === iid), by) }));
export const removeItem = (d: ResumeDraft, sid: string, iid: string) => mapSection(d, sid, (s) => ({ ...s, items: s.items.filter((i) => i.id !== iid) }));
export const addItem = (d: ResumeDraft, sid: string, id: string) => mapSection(d, sid, (s) => ({ ...s, items: [...s.items, { id, heading: "", sub: "", entry_id: null, skills_used: [], bullets: [] }] }));
export const setSectionTitle = (d: ResumeDraft, sid: string, title: string) => mapSection(d, sid, (s) => ({ ...s, title }));
export const moveSection = (d: ResumeDraft, sid: string, by: -1 | 1): ResumeDraft => ({ ...d, sections: move(d.sections, d.sections.findIndex((s) => s.id === sid), by) });
export const removeSection = (d: ResumeDraft, sid: string): ResumeDraft => ({ ...d, sections: d.sections.filter((s) => s.id !== sid) });
export function addSection(d: ResumeDraft, id: string, title = "Additional"): ResumeDraft {
  return { ...d, sections: [...d.sections, { id, kind: "custom", title, items: [{ id: id + ":i", heading: "", sub: "", entry_id: null, skills_used: [], bullets: [{ id: id + ":b", text: "", source_id: null, bold: [] }] }] }] };
}

let n = 0;
export const newId = (prefix: string): string => `${prefix}-${Date.now().toString(36)}-${(n++).toString(36)}`;

// ---------------------------------------------------------------- stale drafts are rebuilt on open; the old one is kept as a backup
export const REBUILT_NOTICE = "We rebuilt this draft because your profile or the app changed since you last saved. Your earlier version is kept below as a backup.";
/** The one-line notice shows while the fresh build is open and not yet saved. */
export const showRebuiltNotice = (rebuilt: boolean, saved: ResumeDraft | null): boolean => rebuilt && !saved;
/** "Restore earlier version" is offered whenever a backup exists. */
export const canRestore = (backupSavedAt: string | null | undefined): boolean => !!backupSavedAt;
