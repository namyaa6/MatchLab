// @ts-ignore node built-ins
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { appliedChips, chipSig, syncProfileChips } from "./syncChips";
import type { Constraint } from "../types/api";

const text = (key: string, value: unknown, confirmed = false): Constraint => ({ key, value, hard: true, confirmed_by_user: confirmed, source: null });
const prof = (key: string, value: unknown, confirmed = true): Constraint => ({ key, value, hard: true, confirmed_by_user: confirmed, source: "profile" });

describe("syncing chips from saved preferences (Update results)", () => {
  it("adds a new saved preference as a chip, already Confirmed, without touching the others", () => {
    const cur = [text("type", "internship")];
    const r = syncProfileChips(cur, [prof("company", { size: ["startup"] })]);
    expect(r.chips.map((c) => c.key)).toEqual(["type", "company"]);
    expect(r.chips[0]).toBe(cur[0]);
    expect(r.chips[1].confirmed_by_user).toBe(true);
    expect(r.changed).toBe(true);
  });
  it("updates a changed preference in place (same key, new value)", () => {
    const r = syncProfileChips([text("type", "internship"), prof("company", { size: ["startup"] })], [prof("company", { size: ["small"] })]);
    expect(r.chips.map((c) => c.key)).toEqual(["type", "company"]);
    expect(r.chips[1].value).toEqual({ size: ["small"] });
  });
  it("removes a chip whose preference was removed on the Profile page", () => {
    const r = syncProfileChips([text("type", "internship"), prof("company", { size: ["startup"] })], []);
    expect(r.chips.map((c) => c.key)).toEqual(["type"]);
    expect(r.changed).toBe(true);
  });
  it("keeps an unchanged chip exactly as it is, including a Confirmed or Unconfirmed state", () => {
    const confirmed = prof("min_pay", { amount: 1, currency: "INR", period: "month" }, true);
    const unconfirmed = prof("pay", "paid", false);
    const cur = [text("type", "internship", true), confirmed, unconfirmed];
    const r = syncProfileChips(cur, [prof("min_pay", { amount: 1, currency: "INR", period: "month" }), prof("pay", "paid")]);
    expect(r.changed).toBe(false);
    expect(r.chips[1]).toBe(confirmed); expect(r.chips[1].confirmed_by_user).toBe(true);
    expect(r.chips[2]).toBe(unconfirmed); expect(r.chips[2].confirmed_by_user).toBe(false);     // Update results never resets it
  });
  it("search text overrides a saved preference of the same kind, and user-edited chips keep their state", () => {
    const own = text("min_pay", { amount: 25000, currency: "INR", period: "month" }, true);
    const r = syncProfileChips([own], [prof("min_pay", { amount: 5000, currency: "INR", period: "month" })]);
    expect(r.chips).toEqual([own]);
    expect(r.changed).toBe(false);
  });
  it("does not bring back a chip the user removed, until the saved value changes", () => {
    const f = prof("company", { size: ["startup"] });
    expect(syncProfileChips([], [f], [chipSig(f)]).chips).toEqual([]);
    expect(syncProfileChips([], [prof("company", { size: ["small"] })], [chipSig(f)]).chips.length).toBe(1);
  });
  it("profile chips arrive Confirmed, text chips Suggested (as the server sends them)", () => {
    const r = syncProfileChips([text("type", "internship", false)], [prof("types", ["internship"])]);
    expect(r.chips.find((c) => c.source === "profile")!.confirmed_by_user).toBe(true);
    expect(r.chips.find((c) => c.source !== "profile")!.confirmed_by_user).toBe(false);
  });
});

describe("Applied filters match the chips shown", () => {
  it("lists exactly the confirmed chips", () => {
    const hard = [text("type", "internship", false), prof("pay", "paid", true), prof("company", { size: ["large"] }, false)];
    expect(appliedChips(hard).map((c) => c.key)).toEqual(["pay"]);
  });
  const d = readFileSync(new URL("../pages/Discover.tsx", import.meta.url), "utf-8") as string;
  it("Discover builds that line from the chips on screen, not from an older response", () => {
    expect(d).toContain("appliedChips(hard ?? [])");
    expect(d).not.toContain("data.intent.hard_constraints");
  });
  it("Update results fetches the latest preferences first; paging reuses the chips; Read my search keeps profile chip state", () => {
    expect(d).toContain('mode: "sync" | "as-is" = "sync"');
    expect(d).toContain('run(page - 1, false, "as-is")');
    expect(d).toContain("keepProfile(hard ?? [])");
  });
  it("switching back to the Discover tab re-reads them", () => {
    expect(d).toContain("}, [active]);");
    expect(readFileSync(new URL("../App.tsx", import.meta.url), "utf-8")).toContain('active={tab === "discover"}');
  });
  it("editing a chip makes it the user's own", () => {
    expect(readFileSync(new URL("../components/IntentChips.tsx", import.meta.url), "utf-8")).toContain("source: null");
  });
});
