import { describe, expect, it } from "vitest";
import { cardSummary, fitReason, tally } from "./fit";
import { canApplyOfficially, freshnessText, linkNote } from "./job";
import type { Job, MatchRecord } from "../types/api";

const job = (u: Partial<Job>) => ({ official_link_status: "none", verification_status: "unknown", apply_url: null, checked_at: null, check_stale: false, ...u }) as Job;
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
