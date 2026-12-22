import { describe, expect, it } from "vitest";
import { chipText, placeText } from "./format";
import type { Job } from "../types/api";

const c = (key: string, value: unknown) => ({ key, value, hard: true, confirmed_by_user: false });
const job = (u: Partial<Job>) => ({ work_mode: null, remote_region: null, location: null, ...u }) as Job;

describe("chipText", () => {
  it("writes remote India as readable text", () => {
    expect(chipText(c("location", { any_of: [{ city: null, work_mode: "remote", region: "India" }] }))).toBe("Location: remote (India)");
  });
  it("writes city or remote", () => {
    expect(chipText(c("location", { any_of: [{ city: "Pune", work_mode: null, region: null }, { city: null, work_mode: "remote", region: null }] })))
      .toBe("Location: Pune or remote");
  });
  it("never prints JSON", () => {
    for (const x of [c("min_pay", { amount: 25000, currency: "INR", period: "month" }), c("pay", "paid"), c("type", "internship")])
      expect(chipText(x)).not.toMatch(/[{}"]/);
  });
});

describe("placeText", () => {
  it("shows Remote (India) instead of location not stated", () => {
    expect(placeText(job({ work_mode: "remote", remote_region: "India" }))).toBe("Remote (India)");
    expect(placeText(job({ work_mode: "remote" }))).toBe("Remote (region not stated)");
    expect(placeText(job({ work_mode: "onsite", location: "Pune" }))).toBe("Pune · onsite");
  });
});
