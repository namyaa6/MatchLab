// @ts-ignore node built-ins (tests read source files to check wording that lives in JSX)
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { detailsWidth } from "../components/ResumeEditor";
import { fontStack, previewStyles } from "./resumeStyle";
import type { ResumeStyle } from "../types/api";

const src = (p: string): string => readFileSync(new URL(p, import.meta.url), "utf-8");

describe("chip rows and constraint labels", () => {
  it("every chip keeps its action buttons on the right of the same row (wrapping only when narrow)", () => {
    const s = src("../components/IntentChips.tsx");
    expect(s).toContain('className="min-w-[12rem] flex-1"');                       // text takes the free space
    expect(s).toContain("ml-auto flex flex-wrap items-center justify-end gap-2");  // buttons pushed right, may wrap on narrow widths
    expect(s).toContain("From your profile");                                      // the badge stays inside the text block
  });
  it("job detail names the company filter 'Company'", () => {
    expect(src("../components/JobDetail.tsx")).toContain('company: "Company"');
  });
});

describe("resume editor layout", () => {
  it("sizes the date box to its text so a range stays on one line, within limits", () => {
    expect(detailsWidth("Jun 2026 - Aug 2026")).toBe("21ch");
    expect(detailsWidth("")).toBe("12ch");
    expect(detailsWidth("x".repeat(200))).toBe("38ch");
  });
  it("keeps the move/remove controls apart from the date box", () => {
    expect(src("../components/ResumeEditor.tsx")).toContain('<Tools className="ml-2"');
  });
});

const style: ResumeStyle = {
  source: "extracted", columns: 1, item_gap: 6,
  page: { width: 595, height: 842, margin_left: 30, margin_right: 30, margin_top: 20, margin_bottom: 30 },
  bands: [{ edge: "top", offset: 0, height: 9, color: "#ff8800" }, { edge: "bottom", offset: 0, height: 6, color: "#0000aa" }],
  name: { font: "Montserrat", bold: true, italic: false, size: 27, color: "#aa0000", align: "left" },
  contact: { font: "Inter", bold: false, italic: false, size: 8.5, color: "#222222", separator: "|", link_color: "#aa00aa", link_bold: true },
  heading: { font: "Montserrat", bold: true, italic: false, size: 11, color: "#00aa00", case: "upper", rule: { color: "#0000aa", thickness: 1.5 }, space_before: 6, space_after: 1 },
  tagline: { font: "Montserrat", bold: true, italic: false, size: 12.5, color: "#0e8a8a" },
  skill_label: { label: { font: "Inter", bold: true, italic: false, size: 9.5, color: "#0e8a8a" }, value: { font: "Inter", bold: false, italic: false, size: 9.5, color: "#1f2933" }, separator: "," },
  used: { label: { font: "Inter", bold: true, italic: false, size: 8.6, color: "#0e8a8a" }, value: { font: "Inter", bold: false, italic: false, size: 8.6, color: "#4a5560" }, separator: "·" },
  item: { font: "Inter", bold: true, italic: false, size: 9.5, color: "#112244" },
  sub: { font: "Inter", bold: false, italic: false, size: 9.5, color: "#222222", align: "right" },
  body: { font: "Inter", bold: false, italic: false, size: 9.5, color: "#222222", leading: 10.6 },
  bullet: { shape: "square", char: "•", size: 3, color: "#00aaaa", marker_x: 6, rise: 2.8, text_indent: 16 },
};

describe("preview style (same values as the exports)", () => {
  const ps = previewStyles(style);
  it("uses the export's colours, heading case, rule and bullet", () => {
    expect(ps.name.color).toBe("#aa0000");
    expect(ps.heading).toMatchObject({ color: "#00aa00", textTransform: "uppercase", borderBottom: "2px solid #0000aa" });
    expect(ps.bulletChar).toBe("");
    expect(ps.bulletBox).toMatchObject({ background: "#00aaaa", width: "4px", height: "4px" });
    expect(ps.link).toMatchObject({ color: "#aa00aa", fontWeight: 700 });
  });
  it("scales points to pixels at 96 dpi and draws the page bands", () => {
    expect(ps.name.fontSize).toBe("36px");
    expect(ps.page.paddingLeft).toBe("40px");
    expect(ps.topBands[0]).toMatchObject({ top: "0px", height: "12px", background: "#ff8800" });
    expect(ps.bottomBands[0]).toMatchObject({ bottom: "0px", background: "#0000aa" });
  });
  it("falls back to a built-in font of the same kind", () => {
    expect(fontStack("Montserrat")).toContain("Arial");
    expect(fontStack("Georgia")).toContain("Times New Roman");
  });
  it("uses a text bullet when the style has one", () => {
    expect(previewStyles({ ...style, bullet: { ...style.bullet, shape: "char", char: "▪" } }).bulletChar).toBe("▪");
  });
});

import { boldSegments, joinValues } from "./resumeStyle";
import * as R from "./resumeDraft";
import type { ResumeDraft } from "../types/api";

describe("fidelity blocks in the editor", () => {
  it("shows the resume's bold phrases only where they occur, and never adds any", () => {
    expect(boldSegments("Cut errors by 42% and 600+ tests", ["42%"])).toEqual([
      { text: "Cut errors by ", bold: false }, { text: "42%", bold: true }, { text: " and 600+ tests", bold: false }]);
    expect(boldSegments("No numbers here", ["42%"]).every((s) => !s.bold)).toBe(true);
    expect(boldSegments("", ["x"])).toEqual([]);
  });
  it("joins values with the style's separator", () => {
    expect(joinValues(["Python", "Docker", " "], "·")).toBe("Python · Docker");
    expect(joinValues(["Python", "Docker"], ",")).toBe("Python, Docker");
  });
  it("edits skills used as comma text and counts it as an edit", () => {
    const item = { id: "i", heading: "H", sub: "", entry_id: "p1", skills_used: ["Python"], bullets: [] };
    const d: ResumeDraft = { candidate_id: "c", job_id: "j", candidate_revision: 1, header: { name: "", email: "", phone: "", links: [], tagline: "", location: "" },
      sections: [{ id: "projects", kind: "projects", title: "Projects", items: [item] }] };
    const next = R.setSkillsUsed(d, "projects", "i", "Python, Docker");
    expect(next.sections[0].items[0].skills_used.map((x) => x.trim())).toEqual(["Python", "Docker"]);
    expect(R.itemEdited(next.sections[0].items[0], item)).toBe(true);
    expect(R.itemEdited(item, item)).toBe(false);
  });
  it("the editor has the tagline, location, summary, category, skills-used and bold pieces and they can be edited or removed", () => {
    const s = src("../components/ResumeEditor.tsx");
    for (const piece of ['aria-label="Tagline"', 'aria-label="Location"', 'aria-label="Skills used, separated by commas"', 'aria-label="Category"', "BoldAware", 'kind === "summary"', "Optional: a short summary in your own words"]) {
      expect(s).toContain(piece);
    }
    expect(s).toContain("Tools what={`section");                                     // any section, summary included, can be moved or removed
    expect(src("../components/BoldAware.tsx")).toContain("<strong");
  });
});

describe("stale drafts are rebuilt on open and the old one can be restored", () => {
  const draft = { candidate_id: "c", job_id: "j", candidate_revision: 1, draft_version: 1, header: { name: "", email: "", phone: "", links: [], tagline: "", location: "" }, sections: [] } as never;
  it("the notice has the agreed wording and shows only for a fresh, unsaved rebuild", async () => {
    const R = await import("./resumeDraft");
    expect(R.REBUILT_NOTICE).toBe("We rebuilt this draft because your profile or the app changed since you last saved. Your earlier version is kept below as a backup.");
    expect(R.showRebuiltNotice(true, null)).toBe(true);
    expect(R.showRebuiltNotice(true, draft)).toBe(false);          // once saved, the line goes away
    expect(R.showRebuiltNotice(false, null)).toBe(false);          // a normal build or an unchanged saved draft shows nothing
  });
  it("the restore button is offered only when a backup exists", async () => {
    const R = await import("./resumeDraft");
    expect(R.canRestore("2026-12-22T10:00:00+00:00")).toBe(true);
    expect(R.canRestore(null)).toBe(false);
    expect(R.canRestore(undefined)).toBe(false);
  });
  it("the Resume builder page wires the notice and a 'Restore earlier version' button to the restore call", () => {
    const s = src("../pages/ResumeBuilder.tsx");
    expect(s).toContain("REBUILT_NOTICE");
    expect(s).toContain("Restore earlier version");
    expect(s).toContain("restoreDraft(cand, jobId)");
    expect(s).toContain("canRestore(backupAt)");
  });
});

describe("evidence lines show proper skill names (display only)", () => {
  it("'Skills used' and 'Skills list' lines use the display map; bullets and uploaded profiles are left alone", async () => {
    const D = await import("./display");
    D.setDisplayNames({ "github actions": "GitHub Actions", "gemini api": "Gemini API", sqlite: "SQLite", python: "Python" });
    expect(D.displaySnippet("Skills used: python, gemini api, sqlite, github actions", "redacted_real")).toBe("Skills used: Python, Gemini API, SQLite, GitHub Actions");
    expect(D.displaySnippet("Skills list: sqlite (accepted by user; source: resume)", "redacted_real")).toBe("Skills list: SQLite (accepted by user; source: resume)");
    expect(D.displaySnippet("Built a tool with python and sqlite.", "redacted_real")).toBe("Built a tool with python and sqlite.");   // sentences are never rewritten
    expect(D.displaySnippet("Skills used: python, gemini api", "upload_ab12cd34")).toBe("Skills used: python, gemini api");          // the upload's own spelling
    expect(D.displaySnippet("Skills used: some unknown tool", "redacted_real")).toBe("Skills used: some unknown tool");
  });
  it("the requirement panel passes the profile id so uploads keep their spelling", () => {
    expect(src("../components/RequirementChips.tsx")).toContain("displaySnippet(s, candidateId)");
    expect(src("../components/JobDetail.tsx")).toContain("candidateId={m.record.candidate_id}");
  });
});
