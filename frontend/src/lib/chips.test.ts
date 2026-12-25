import { describe, expect, it } from "vitest";
import { chipEffect, chipLabel, confirmAll, countSuggested, locationFields, locationValue, withConfirmed } from "./chips";
import type { Constraint } from "../types/api";

const c = (key: string, value: unknown, confirmed = false): Constraint => ({ key, value, hard: true, confirmed_by_user: confirmed } as Constraint);
const remoteIndia = { any_of: [{ city: null, work_mode: "remote", region: "India" }] };

describe("chip confirm flow", () => {
  it("suggested chips say they are not applied yet; confirmed ones say what they do", () => {
    expect(chipEffect(c("pay", "paid"))).toMatch(/^Not applied yet\. If you confirm it: only shows paid roles/);
    expect(chipEffect(c("pay", "paid", true))).toMatch(/^Only shows paid roles/);
  });
  it("confirm / unconfirm / confirm all / count", () => {
    const hard = [c("pay", "paid"), c("type", "internship"), c("location", remoteIndia)];
    expect(countSuggested(hard)).toBe(3);
    expect(withConfirmed(hard[0], true).confirmed_by_user).toBe(true);
    expect(hard[0].confirmed_by_user).toBe(false);             // immutable
    expect(countSuggested(confirmAll(hard))).toBe(0);
    expect(countSuggested(confirmAll(hard).map((x, i) => (i === 1 ? withConfirmed(x, false) : x)))).toBe(1);
  });
  it("role words never hide roles", () => { expect(chipEffect(c("role_terms", ["ai"]))).toMatch(/never hides/); });
});

describe("chip text", () => {
  it("is readable, never JSON", () => {
    expect(chipLabel(c("location", remoteIndia))).toBe("Location: remote (India)");
    for (const x of [c("min_pay", { amount: 25000, currency: "INR", period: "month" }), c("type", "internship")])
      expect(chipLabel(x)).not.toMatch(/[{}"]/);
  });
});

describe("editing the location", () => {
  it("round-trips fields <-> value", () => {
    const f = locationFields(remoteIndia);
    expect(f).toEqual({ city: "", onsite: false, remote: true, region: "India" });
    expect(locationValue(f)).toEqual(remoteIndia);
    expect(locationValue({ city: "Pune", onsite: false, remote: true, region: "" })!.any_of.length).toBe(2);
  });
  it("returns null when nothing is left, so the editor can refuse an empty location", () => {
    expect(locationValue({ city: " ", onsite: false, remote: false, region: "" })).toBeNull();
  });
});

describe("the minimum stipend chip and the card score wording", () => {
  it("reads 'Minimum stipend: \u20b930,000 per month'", async () => {
    const { chipLabel } = await import("./chips");
    expect(chipLabel({ key: "min_pay", value: { amount: 30000, currency: "INR", period: "month" }, hard: true, confirmed_by_user: false } as never)).toBe("Minimum stipend: \u20b930,000 per month");
  });
});
