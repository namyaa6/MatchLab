// @ts-ignore node built-ins
import { existsSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { resolveTab, TABS } from "./nav";

const at = (p: string): string => new URL(p, import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const src = (p: string): string => readFileSync(new URL(p, import.meta.url), "utf-8");

describe("menu and the old Tailor address", () => {
  it("has Discover, Skill gaps and Profile only", () => { expect(TABS.map(([, l]) => l)).toEqual(["Discover", "Skill gaps", "Profile"]); });
  it("sends the old Tailor path or hash to Discover", () => {
    for (const [path, hash] of [["/tailor", ""], ["/", "#tailor"], ["/", "#/tailor"], ["/Tailor/", ""]]) expect(resolveTab(path, hash)).toEqual({ tab: "discover", redirected: true });
    expect(resolveTab("/", "")).toEqual({ tab: "discover", redirected: false });
    expect(resolveTab("/skills", "")).toEqual({ tab: "discover", redirected: false });
  });
  it("App uses it and no longer imports the page", () => {
    const app = src("../App.tsx");
    expect(app).toContain("resolveTab("); expect(app).toContain("replaceState"); expect(app).not.toMatch(/pages\/Tailor|Tailor resume|<Tailor/);
  });
});

describe("old Tailor page code is removed", () => {
  it("deletes the page and the parts only it used", () => {
    for (const f of ["../pages/Tailor.tsx", "../components/DiffView.tsx", "../components/diff.ts", "../components/diff.test.ts"]) expect(existsSync(at(f))).toBe(false);
  });
  it("keeps what the builder, Skill gaps and Profile use", () => {
    for (const f of ["../pages/ResumeBuilder.tsx", "../pages/Gaps.tsx", "../pages/Profile.tsx", "../components/ProfilePanel.tsx", "../components/draft.ts"]) expect(existsSync(at(f))).toBe(true);
    const c = src("../api/client.ts");
    for (const kept of ["saveProfile", "StaleRevisionError", "buildDraft", "saveDraft", "exportDraft", "getGaps"]) expect(c).toContain(kept);
    expect(c).not.toMatch(/(?<!Draft)RefusedError/);
    for (const gone of ["listPatches", "manualPatch", "export const tailor", "export const decide", "getJobs"]) expect(c).not.toContain(gone);
  });
  it("no screen links to a Tailor tab", () => {
    for (const f of ["../pages/Gaps.tsx", "../components/JobDetail.tsx", "../pages/Discover.tsx", "../App.tsx"]) expect(src(f)).not.toMatch(/Tailor resume|"tailor"/);
  });
});
