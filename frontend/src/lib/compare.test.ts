// @ts-ignore node built-ins (the test reads the component source)
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { changeCount, changeLines } from "./compare";

describe("Original vs tailored panel", () => {
  it("counts only real changes and shows 'No changes.' for an empty section", () => {
    const v = { against: "profile", note: "", changed: true, sections: [{ id: "a", title: "A", lines: ["No changes."] }, { id: "b", title: "B", lines: ["Skills reordered.", "Dropped: x."] }] } as never;
    expect(changeCount(v)).toBe(2);
    expect(changeLines([])).toEqual(["No changes."]);
  });
  it("is a collapsible panel that starts closed and sits in the resume builder without changing the editor", () => {
    const c = readFileSync(new URL("../components/CompareOriginal.tsx", import.meta.url), "utf-8");
    expect(c).toContain("<details");
    expect(c).not.toMatch(/<details[^>]*\bopen\b(?!=)/);              // no "open" attribute: closed by default
    expect(c).toContain("Original vs tailored");
    expect(c).toContain("if (!open) return;");                        // nothing is requested until it is opened
    const b = readFileSync(new URL("../pages/ResumeBuilder.tsx", import.meta.url), "utf-8");
    expect(b).toContain("<CompareOriginal cand={cand} jobId={jobId} draft={draft} />");
    expect(b).toContain("<ResumeEditor draft={draft}");
  });
});
