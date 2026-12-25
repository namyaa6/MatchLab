// @ts-ignore node built-ins (tests read source files)
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { cardSummary, fitReason, tally } from "./fit";
import { canApplyOfficially, freshnessText, hasRealLink, linkNote, sourceLink, usableUrl } from "./job";
import type { Job, MatchRecord } from "../types/api";

const job = (u: Partial<Job>) => ({ official_link_status: "none", verification_status: "unknown", apply_url: null, source_url: "https://x.example/p", official_url: null, checked_at: null, check_stale: false, ...u }) as Job;
const rm = (state: string, category = "required") => ({ state, category }) as any;
const rec = (u: Partial<MatchRecord>) => ({ fit: 0.5, fit_label: "Good", unknown_coverage: 0.25, limited_requirement_info: false,
  requirement_matches: [rm("supported"), rm("supported"), rm("unknown"), rm("partial")], ...u }) as MatchRecord;

describe("Apply on official site", () => {
  it("only for a confirmed link on a verified-open role", () => {
    expect(canApplyOfficially(job({ official_link_status: "confirmed", verification_status: "verified_active", apply_url: "https://x.example/a" }))).toBe(true);
    expect(canApplyOfficially(job({ official_link_status: "confirmed", verification_status: "unknown", apply_url: "https://x.example/a" }))).toBe(false);
    expect(canApplyOfficially(job({ official_link_status: "unconfirmed", verification_status: "verified_active", apply_url: "https://x.example/a" }))).toBe(false);
    expect(canApplyOfficially(job({ official_link_status: "confirmed", verification_status: "verified_active", apply_url: null }))).toBe(false);
  });
  it("explains the link status", () => {
    expect(linkNote(job({ official_link_status: "mismatch" }))).toMatch(/different role/);
    expect(linkNote(job({}))).toMatch(/No official/);
  });
});

describe("freshness text", () => {
  it("never claims open without a check", () => {
    expect(freshnessText(job({}))).toMatch(/Never checked/);
    expect(freshnessText(job({ verification_status: "verified_active", checked_at: "2026-01-02T10:00:00" }))).toMatch(/Checked and open on 2026-01-02/);
    expect(freshnessText(job({ verification_status: "verified_active", checked_at: "2026-01-02T10:00:00", check_stale: true }))).toMatch(/older than 24 hours/);
  });
});

describe("fit explanation", () => {
  it("counts requirement states", () => {
    expect(tally(rec({}).requirement_matches, "required")).toMatchObject({ supported: 2, partial: 1, unknown: 1, total: 4 });
    expect(fitReason(rec({}))).toBe("Good: 2 of 4 required requirements backed by your evidence, 1 only partly (a related skill), 1 not evidenced yet.");
    expect(cardSummary(rec({}))).toBe("2 of 4 required requirements backed by your evidence. 1 not evidenced yet.");
  });
  it("handles no score and capped fit", () => {
    expect(fitReason(rec({ fit: null }))).toMatch(/no fit score/);
    expect(fitReason(rec({ limited_requirement_info: true }))).toMatch(/can't be Strong/);
  });
});

describe("source link and freshness never claim more than the data has", () => {
  const confirmed = { official_link_status: "confirmed", verification_status: "verified_active", official_url: "https://jobs.example/co/1", apply_url: "https://jobs.example/co/1", source_url: "https://jobs.example/co/1" } as const;
  it("a confirmed official link on an open role is the apply button", () => {
    expect(sourceLink(job({ ...confirmed }))).toEqual({ kind: "official", url: "https://jobs.example/co/1", label: "Apply on official site" });
  });
  it("an official URL that is not confirmed open is shown under its own label, not as the apply button", () => {
    const l = sourceLink(job({ ...confirmed, verification_status: "unknown" }));
    expect(l.kind).toBe("company_page");
    expect(l.label).toMatch(/not confirmed/);
  });
  it("only an original source URL is labelled as not the company's own site", () => {
    const l = sourceLink(job({ source_url: "https://board.example/x", apply_url: "https://board.example/x" }));
    expect(l).toEqual({ kind: "original", url: "https://board.example/x", label: "Original source (not the company's own site)" });
  });
  it("a mismatching official page is never offered", () => {
    expect(sourceLink(job({ official_link_status: "mismatch", official_url: "https://other.example/y", apply_url: "https://other.example/y", source_url: null })).kind).toBe("none");
  });
  it("no link at all says so plainly, and a sample address (.invalid) is not a link", () => {
    expect(sourceLink(job({ source_url: null }))).toEqual({ kind: "none", url: null, label: "No link available" });
    expect(usableUrl("https://example.invalid/jobs/j01")).toBe(false);
    expect(sourceLink(job({ source_url: "https://example.invalid/jobs/j01", apply_url: "https://example.invalid/jobs/j01" })).kind).toBe("none");
  });
  it("no freshness check is shown for a role that has no real page to check", () => {
    const none = job({ source_url: "https://example.invalid/jobs/j01", apply_url: "https://example.invalid/jobs/j01", verification_status: "verified_active", checked_at: "2026-12-21T00:00:00Z" });
    expect(hasRealLink(none)).toBe(false);
    expect(freshnessText(none)).toMatch(/Not checked: there is no real posting page/);
    expect(freshnessText(none)).not.toMatch(/Checked and open/);
    expect(freshnessText(job({ ...confirmed, checked_at: "2026-12-21T00:00:00Z" }))).toMatch(/Checked and open on 2026-12-21/);   // a real page keeps its check
  });
});

describe("card score wording (display only)", () => {
  it("shows both numbers in plain words, with help text matching Job detail", async () => {
    const { scoreLine, SCORE_HELP } = await import("./fit");
    expect(scoreLine({ fit: 0.82, score: 0.88 } as MatchRecord)).toBe("Fit 0.82 \u00b7 Ranking 0.88");
    expect(scoreLine({ fit: null, score: 0.5 } as MatchRecord)).toBe("Ranking 0.50");
    expect(scoreLine({ fit: null, score: null } as MatchRecord)).toBeNull();                 // "Insufficient information": no numbers at all
    expect(SCORE_HELP).toBe("Fit comes from your evidence. Ranking adds how well the search matches, and sets the order.");
  });
  it("the card uses it with a tooltip and no longer prints a bare 'Score'", () => {
    const s = readFileSync(new URL("../components/JobCard.tsx", import.meta.url), "utf-8");
    expect(s).toContain("title={SCORE_HELP}");
    expect(s).not.toMatch(/Score \{r\.score/);
    expect(readFileSync(new URL("../components/JobDetail.tsx", import.meta.url), "utf-8")).toContain("Fit (from your evidence)");
  });
});
