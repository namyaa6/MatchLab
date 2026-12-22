import { describe, expect, it } from "vitest";
import { friendlyError, ApiError } from "./errors";
import { FALLBACK_REASON, reasonLines, reasonText, uniqueReasons } from "./reasons";

describe("plain-language reasons", () => {
  it("never shows a raw code", () => {
    for (const c of ["freshness_unknown", "grad_year_not_stated", "grad_year_mismatch", "location_mismatch", "pay_unknown"])
      expect(reasonText(c)).not.toMatch(/_/);
  });
  it("falls back for an unknown code instead of printing it", () => {
    expect(reasonText("brand_new_code")).toBe(FALLBACK_REASON);
  });
  it("turns counts into sentences with the count", () => {
    const lines = reasonLines({ grad_year_mismatch: 7, location_mismatch: 1 });
    expect(lines.length).toBe(2);
    expect(lines.join(" ")).toMatch(/7/);
    expect(lines.join(" ")).not.toMatch(/_/);
  });
  it("de-duplicates", () => { expect(uniqueReasons(["pay_unknown", "pay_unknown"]).length).toBe(1); });
});

describe("friendlyError", () => {
  it("explains a network failure", () => { expect(friendlyError(new TypeError("Failed to fetch"))).toMatch(/can't reach/i); });
  it("explains status codes without jargon", () => {
    expect(friendlyError(new ApiError(404, "x"))).toMatch(/couldn't find/i);
    expect(friendlyError(new ApiError(409, "x"))).toMatch(/changed/i);
    expect(friendlyError(new ApiError(500, "x"))).toMatch(/problem/i);
    expect(friendlyError(new ApiError(422, "Pick a city"))).toBe("Pick a city");
  });
});
