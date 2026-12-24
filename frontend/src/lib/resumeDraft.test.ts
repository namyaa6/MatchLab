// @ts-ignore node built-ins
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { displayName, setDisplayNames } from "./display";
import * as R from "./resumeDraft";
import type { ResumeDraft } from "../types/api";

const src = (p: string): string => readFileSync(new URL(p, import.meta.url), "utf-8");
const mk = (): ResumeDraft => ({
  candidate_id: "c", job_id: "j", candidate_revision: 1, header: { name: "", email: "", phone: "", links: [], tagline: "", location: "" },
  sections: [
    { id: "skills", kind: "skills", title: "Technical skills", items: [{ id: "skills:all", heading: "", sub: "", entry_id: null, skills_used: [], bullets: [{ id: "skills:text", text: "Python, SQL", source_id: "skills", bold: [] }] }] },
    { id: "projects", kind: "projects", title: "Projects", items: [
      { id: "projects:p1", heading: "One", sub: "", entry_id: "p1", skills_used: [], bullets: [{ id: "a", text: "First bullet", source_id: "a", bold: [] }, { id: "b", text: "Second bullet", source_id: "b", bold: [] }] },
      { id: "projects:p2", heading: "Two", sub: "", entry_id: "p2", skills_used: [], bullets: [{ id: "c", text: "Third", source_id: "c", bold: [] }] }] },
  ],
});

describe("edit markers and resets", () => {
  it("marks edited and added bullets and edited headings", () => {
    const base = mk();
    let d = R.setBulletText(base, "projects", "projects:p1", "a", "First bullet, changed");
    d = R.addBullet(d, "projects", "projects:p1", "n1");
    const item = d.sections[1].items[0], bItem = base.sections[1].items[0];
    expect(item.bullets.map((b) => R.bulletState(b, bItem))).toEqual(["edited", "same", "added"]);
    expect(R.itemEdited(R.setItemField(d, "projects", "projects:p1", "heading", "Uno").sections[1].items[0], bItem)).toBe(true);
    expect(R.itemEdited(bItem, bItem)).toBe(false);
  });
  it("resets one section or the whole draft, keeping the contact header", () => {
    const base = mk();
    let d = R.setBulletText(base, "projects", "projects:p1", "a", "changed");
    d = R.setBulletText(d, "skills", "skills:all", "skills:text", "Python");
    d = { ...d, header: { ...d.header, name: "X" } };
    const one = R.resetSection(d, base, "projects");
    expect(one.sections[1]).toEqual(base.sections[1]);
    expect(one.sections[0].items[0].bullets[0].text).toBe("Python");          // other sections untouched
    const all = R.resetAll(d, base);
    expect(all.sections).toEqual(base.sections);
    expect(all.header.name).toBe("X");
  });
  it("Reset whole draft brings back the tailored tagline but keeps the contact header", () => {
    const base = { ...mk(), header: { ...mk().header, tagline: "AI Intern candidate | B.Tech AI & ML | Python" } };
    const d = { ...base, header: { ...base.header, name: "X", tagline: "my own words" } };
    const all = R.resetAll(d, base);
    expect(all.header.tagline).toBe("AI Intern candidate | B.Tech AI & ML | Python");
    expect(all.header.name).toBe("X");
  });
  it("a section the user added has nothing to reset to, so resetting removes it", () => {
    const base = mk(); const d = R.addSection(base, "new1");
    expect(R.sectionEdited(d.sections[2], undefined)).toBe(true);
    expect(R.resetSection(d, base, "new1").sections.length).toBe(2);
  });
  it("tracks the saved / unsaved state", () => {
    const d = mk();
    expect(R.isDirty(d, null)).toBe(true);
    expect(R.isDirty(d, mk())).toBe(false);
    expect(R.isDirty(R.setBulletText(d, "projects", "projects:p1", "a", "z"), mk())).toBe(true);
  });
});

describe("adding, removing and reordering", () => {
  it("moves and removes bullets, items and sections", () => {
    const d = mk();
    expect(R.moveBullet(d, "projects", "projects:p1", "b", -1).sections[1].items[0].bullets.map((b) => b.id)).toEqual(["b", "a"]);
    expect(R.moveBullet(d, "projects", "projects:p1", "a", -1)).toEqual(d);        // already first
    expect(R.removeBullet(d, "projects", "projects:p1", "a").sections[1].items[0].bullets.length).toBe(1);
    expect(R.moveItem(d, "projects", "projects:p2", -1).sections[1].items.map((i) => i.heading)).toEqual(["Two", "One"]);
    expect(R.moveSection(d, "projects", -1).sections.map((s) => s.id)).toEqual(["projects", "skills"]);
    expect(R.removeSection(d, "skills").sections.map((s) => s.id)).toEqual(["projects"]);
    expect(R.addSection(d, "x", "Awards").sections[2]).toMatchObject({ kind: "custom", title: "Awards" });
    expect(R.newId("b")).not.toBe(R.newId("b"));
  });
});

describe("page warning", () => {
  const filler = (n: number): ResumeDraft => ({ ...mk(), sections: [{ id: "projects", kind: "projects", title: "Projects", items: [
    { id: "i", heading: "H", sub: "", entry_id: null, skills_used: [], bullets: Array.from({ length: n }, (_, k) => ({ id: "b" + k, text: "x".repeat(200), source_id: null, bold: [] })) }] }] });
  it("is fine on one page, warns past one, and strongly warns past two", () => {
    expect(R.estimatePages(mk())).toBe(1);
    expect(R.pageWarning(1).level).toBe("ok");
    expect(R.estimatePages(filler(30))).toBeGreaterThanOrEqual(2);
    expect(R.pageWarning(2).level).toBe("soft");
    expect(R.estimatePages(filler(80))).toBeGreaterThan(2);
    expect(R.pageWarning(3).level).toBe("hard");
    expect(R.pageWarning(3).text).toMatch(/too long/);
  });
  it("grows as the user types", () => {
    const d = filler(10); expect(R.estimatePages(R.setBulletText(d, "projects", "i", "b0", "y".repeat(100000)))).toBeGreaterThan(R.estimatePages(d));
  });
});

describe("proper skill casing comes from the server's alias data", () => {
  it("overrides the built-in list and still leaves unknown names alone", () => {
    setDisplayNames({ pytorch: "PyTorch", "brand new tool": "Brand New Tool" });
    expect(displayName("pytorch")).toBe("PyTorch");
    expect(displayName("brand new tool")).toBe("Brand New Tool");
    expect(displayName("something else")).toBe("something else");
  });
  it("App loads the map once at start", () => { expect(src("../App.tsx")).toContain("getSkillDisplay()"); });
});

describe("screens", () => {
  it("job detail offers Build tailored resume, and Discover opens the builder", () => {
    expect(src("../components/JobDetail.tsx")).toContain("Build tailored resume");
    expect(src("../pages/Discover.tsx")).toContain("<ResumeBuilder");
  });
  it("export is disabled until the draft is saved; unsaved/saved state is shown", () => {
    const b = src("../pages/ResumeBuilder.tsx");
    expect(b).toContain('disabled={busy || dirty || !saved} onClick={() => doExport("pdf")}');
    expect(b).toContain("Not saved yet"); expect(b).toContain("Unsaved changes"); expect(b).toContain("Reset whole draft"); expect(b).toContain("Save draft");
  });
  it("the editor has reset-per-section and edited markers", () => {
    const e = src("../components/ResumeEditor.tsx");
    expect(e).toContain("Reset section"); expect(e).toContain("edited"); expect(e).toContain("+ Add bullet"); expect(e).toContain("+ Add a section");
  });
  it("the stipend slider uses the accent colour and the reworded explanation", () => {
    expect(src("../index.css")).toMatch(/input\[type="range"\][^}]*accent-color: var\(--accent\)/);
    const p = src("../components/PreferencesPanel.tsx");
    expect(p).not.toContain("shown for reference only");
    expect(p).toContain("roles are filtered on the monthly amount");
  });
});
