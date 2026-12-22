import { describe, expect, it } from "vitest";
import { buildPatch, changeCount, draftFrom } from "./draft";
import type { Profile } from "../types/api";

const profile = {
  id: "p", revision: 3, stale_records: 0, resume_id: null, grad_year: 2028, location: null, availability_from: "2027-01",
  confirmed_missing_skills: ["java"], projects: [], experience: [],
  skills: [{ name: "python", source: "resume", accepted_by_user: true }, { name: "sql", source: "resume", accepted_by_user: false }],
} as Profile;

describe("draft -> one patch", () => {
  it("an untouched draft makes an empty patch", () => {
    expect(changeCount(buildPatch(profile, draftFrom(profile)))).toBe(0);
  });
  it("several ticks, a missing mark, an undo, an added skill and availability become ONE patch", () => {
    const d = draftFrom(profile);
    d.accepted.python = false;
    d.accepted.sql = true;
    d.missing = ["docker"];            // java undone, docker newly confirmed
    d.added = ["rust"];
    d.availability = "2027-06";
    const patch = buildPatch(profile, d);
    expect(patch).toEqual({
      accept_skills: ["sql"], unaccept_skills: ["python"], add_skills: ["rust"],
      confirm_missing: ["docker"], unconfirm_missing: ["java"], fields: { availability_from: "2027-06" },
    });
    expect(changeCount(patch)).toBe(6);
  });
  it("ticking then unticking again changes nothing", () => {
    const d = draftFrom(profile);
    d.accepted.sql = true;
    d.accepted.sql = false;
    expect(changeCount(buildPatch(profile, d))).toBe(0);
  });
  it("clearing availability sends null", () => {
    const d = draftFrom(profile);
    d.availability = "";
    expect(buildPatch(profile, d).fields).toEqual({ availability_from: null });
  });
});
