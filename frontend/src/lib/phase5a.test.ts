// @ts-ignore node built-ins (tests read source files to check wording that lives in JSX)
import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";
import { matchingPick, quickPickMonth } from "./availability";
import { chipEffect, chipLabel, fromProfile, intentNotes } from "./chips";
import { displayName } from "./display";
import { cardSummary, explanationLines } from "./fit";
import { gapLine } from "./gaps";
import { addUnique, EMPTY_PREFS, isEmptyPrefs, samePrefs, toggle, yearlyText } from "./prefs";
import { profileName, profileOptions } from "./profileNames";
import { countsLine } from "./results";
import { prefersReducedMotion, scrollToEl } from "./scroll";
import type { Constraint, GapItem, MatchRecord } from "../types/api";

const src = (p: string): string => readFileSync(new URL(p, import.meta.url), "utf-8");

describe("Discover wording", () => {
  it("has the new headline with 'fit' as the one italic word", () => {
    const d = src("../pages/Discover.tsx");
    expect(d).toContain('<Heading before="Find internships that actually" em="fit" />');
    expect(d).not.toMatch(/Roles that fit what/);
  });
  it("shows the filters-changed notice and the preferences link", () => {
    const d = src("../pages/Discover.tsx");
    expect(d).toContain("Filters changed. Find roles to update.");
    expect(d).toContain("Edit my preferences");
  });
});

describe("scroll and focus", () => {
  const el = () => ({ scrollIntoView: vi.fn(), focus: vi.fn() });
  it("smooth-scrolls by default and moves focus without a second scroll", () => {
    const e = el(); scrollToEl(e, { focus: true, reduced: false });
    expect(e.scrollIntoView).toHaveBeenCalledWith({ behavior: "smooth", block: "start" });
    expect(e.focus).toHaveBeenCalledWith({ preventScroll: true });
  });
  it("jumps without animation when the user prefers reduced motion", () => {
    const e = el(); scrollToEl(e, { reduced: true });
    expect(e.scrollIntoView).toHaveBeenCalledWith({ behavior: "auto", block: "start" });
    expect(e.focus).not.toHaveBeenCalled();
  });
  it("reads the media query, and ignores a missing element", () => {
    expect(prefersReducedMotion({ matchMedia: () => ({ matches: true }) })).toBe(true);
    expect(prefersReducedMotion({ matchMedia: () => ({ matches: false }) })).toBe(false);
    expect(prefersReducedMotion(undefined)).toBe(false);
    expect(() => scrollToEl(null)).not.toThrow();
  });
});

describe("profile display names", () => {
  it("maps the known profiles and calls anything else an uploaded resume", () => {
    expect(profileName("redacted_real")).toBe("My resume (redacted)");
    expect(profileName("synth_a")).toBe("Sample: AI/ML student");
    expect(profileName("synth_b")).toBe("Sample: Full-stack student");
    expect(profileName("up_1a2b3c")).toBe("Uploaded resume");
  });
  it("numbers several uploads and leaves ids alone", () => {
    const o = profileOptions([{ id: "redacted_real" }, { id: "u1" }, { id: "u2" }]);
    expect(o.map((x) => x.label)).toEqual(["My resume (redacted)", "Uploaded resume 1", "Uploaded resume 2"]);
    expect(o.map((x) => x.id)).toEqual(["redacted_real", "u1", "u2"]);
    expect(profileOptions([{ id: "u1" }])[0].label).toBe("Uploaded resume");
  });
  it("no profile dropdown shows a raw id", () => {
    for (const f of ["../components/CandidatePicker.tsx", "../pages/Discover.tsx"]) expect(src(f)).toContain("profileOptions");
  });
});

describe("display casing list", () => {
  it("covers the requested names, display only", () => {
    const want: Record<string, string> = { css: "CSS", html: "HTML", javascript: "JavaScript", typescript: "TypeScript", mongodb: "MongoDB",
      "rest api": "REST API", rag: "RAG", sql: "SQL", aws: "AWS", linux: "Linux", spark: "Spark", express: "Express" };
    for (const [k, v] of Object.entries(want)) expect(displayName(k)).toBe(v);
    expect(displayName("whatever")).toBe("whatever");
  });
});

const rm = (state: string, category = "required") => ({ state, category, explanation: `e-${state}` }) as any;
const rec = (ms: any[], u: Partial<MatchRecord> = {}) => ({ fit: 0.5, fit_label: "Good", requirement_matches: ms, ...u }) as MatchRecord;

describe("card copy", () => {
  it("says N of M, and only mentions not-evidenced when there are some", () => {
    expect(cardSummary(rec([rm("supported"), rm("supported"), rm("unknown")]))).toBe("2 of 3 required requirements backed by your evidence. 1 not evidenced yet.");
    const all = cardSummary(rec([rm("supported"), rm("supported")]));
    expect(all).toBe("2 of 2 required requirements backed by your evidence.");
    expect(all).not.toMatch(/%|not evidenced/);
  });
  it("never writes a percentage", () => { expect(cardSummary(rec([rm("unknown")], { unknown_coverage: 0 } as any))).not.toMatch(/%/); });
  it("drops the duplicate 'Fit label' line and per-requirement lines from the detail explanation", () => {
    const r = rec([rm("supported")]);
    expect(explanationLines(["Fit score 0.5 = x.", "Fit label: Good.", "e-supported", "Ranking score 0.6."], r)).toEqual(["Fit score 0.5 = x.", "Ranking score 0.6."]);
  });
});

describe("skill gap line", () => {
  const g = (state: string, matched_via: string | null = null) => ({ state, matched_via, label: "react", explanation: "react: unknown, no evidence in your profile." }) as unknown as GapItem;
  it("is one plain sentence, never the lowercase code line", () => {
    for (const s of ["missing", "unknown", "partial"]) expect(gapLine(g(s))).not.toMatch(/react:|, no evidence/);
    expect(gapLine(g("unknown"))).toBe("Nothing in your profile shows this yet.");
    expect(gapLine(g("partial", "pytorch"))).toBe("Only a related skill is evidenced: PyTorch.");
    expect(gapLine(g("missing"))).toMatch(/don't have/);
  });
});

describe("results counts line", () => {
  it("reads like the spec", () => {
    expect(countsLine({ eligible_count: 15, needs_verification_count: 8, excluded_count: 30 })).toBe("15 matches, 8 need a check, 30 ruled out");
    expect(countsLine({ eligible_count: 1, needs_verification_count: 1, excluded_count: 0 })).toBe("1 match, 1 needs a check, 0 ruled out");
  });
});

describe("availability quick picks", () => {
  const today = new Date(2026, 10, 20);       // 20 Nov 2026
  it("fills the same YYYY-MM the profile stores", () => {
    expect(quickPickMonth("Immediately", today)).toBe("2026-11");
    expect(quickPickMonth("15 days", today)).toBe("2026-12");
    expect(quickPickMonth("1 month", today)).toBe("2026-12");
    expect(quickPickMonth("2 months", today)).toBe("2027-01");
    expect(quickPickMonth("3 months", today)).toBe("2027-02");
    expect(quickPickMonth("3+ months", today)).toBe("2027-03");
    expect(matchingPick("2027-01", today)).toBe("2 months");
    expect(matchingPick("2030-01", today)).toBeNull();
  });
});

describe("preferences helpers", () => {
  it("toggles, de-duplicates and shows yearly as text only", () => {
    expect(toggle(["a"], "b")).toEqual(["a", "b"]); expect(toggle(["a", "b"], "a")).toEqual(["b"]);
    expect(addUnique(["Pune"], " pune ")).toEqual(["Pune"]); expect(addUnique(["Pune"], "  New   Delhi ")).toEqual(["Pune", "New Delhi"]);
    expect(yearlyText(20000)).toMatch(/2,40,000/); expect(yearlyText(null)).toBe("no minimum");
  });
  it("no preferences = the empty default", () => {
    expect(isEmptyPrefs(EMPTY_PREFS)).toBe(true);
    expect(isEmptyPrefs({ ...EMPTY_PREFS, paid_only: true })).toBe(false);
    expect(samePrefs(EMPTY_PREFS, { ...EMPTY_PREFS })).toBe(true);
  });
  it("offers no currency choice and only schema job types", () => {
    const p = src("../components/PreferencesPanel.tsx");
    expect(p).not.toMatch(/USD|currency toggle/i);
    expect(p).not.toMatch(/Part-time|Freelance/);
  });
});

describe("preference -> chip flow (display)", () => {
  const chip = (key: string, value: unknown, confirmed = false): Constraint => ({ key, value, hard: true, confirmed_by_user: confirmed, source: "profile" });
  it("marks profile chips and says nothing applies until confirmed", () => {
    const c = chip("types", ["internship", "contract"]);
    expect(fromProfile(c)).toBe(true);
    expect(fromProfile({ ...c, source: null })).toBe(false);
    expect(chipLabel(c)).toBe("Job type: internship or contract");
    expect(chipEffect(c)).toMatch(/^Not applied yet/);
    expect(chipEffect({ ...c, confirmed_by_user: true })).toMatch(/^Only shows internship or contract roles/);
  });
  it("describes company and open-only chips in plain words", () => {
    expect(chipLabel(chip("company", { size: ["startup", "small"], customers: ["b2b"] }))).toBe("Company: size: Startup or Small; customers: B2B");
    expect(chipEffect(chip("company", { size: ["large"] }, true))).toMatch(/Needs a check/);
    expect(chipLabel(chip("open_only", true))).toBe("Only roles confirmed open");
  });
  it("Discover sends the profile id so saved preferences are read, and IntentChips shows the badge", () => {
    expect(src("../pages/Discover.tsx")).toContain("parseIntent(query, cand || undefined)");
    expect(src("../components/IntentChips.tsx")).toContain("From your profile");
  });
});

describe("Notes about conflicting words in the search", () => {
  it("returns the server's notes and nothing when there are none", () => {
    expect(intentNotes({ notes: ["You mentioned both paid and unpaid. We used paid. Edit the chips if that's wrong."] })).toHaveLength(1);
    expect(intentNotes({ notes: [] })).toEqual([]);
    expect(intentNotes({})).toEqual([]);
    expect(intentNotes(null)).toEqual([]);
  });
  it("Discover shows each note in the 'What we understood' area, above the chips", () => {
    const d = src("../pages/Discover.tsx");
    expect(d).toContain("setNotes(intentNotes(i))");
    expect(d.indexOf("{notes.map((n) => <Notice key={n}>{n}</Notice>)}")).toBeGreaterThan(d.indexOf('id="understood"'));
    expect(d.indexOf("{notes.map")).toBeLessThan(d.indexOf("<IntentChips"));
  });
});
