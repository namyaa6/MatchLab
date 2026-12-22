import { describe, expect, it } from "vitest";
import { diffWords, tokens } from "./diff";

const join = (parts: ReturnType<typeof diffWords>, ops: string[]) => parts.filter((p) => ops.includes(p.op)).map((p) => p.text).join("");

describe("diffWords", () => {
  it("rebuilds both sides exactly", () => {
    const a = "Built a FastAPI service with 600+ tests.";
    const b = "Built a FastAPI service with 600+ tests, using PyTorch.";
    const d = diffWords(a, b);
    expect(join(d, ["same", "del"])).toBe(a);
    expect(join(d, ["same", "add"])).toBe(b);
  });
  it("marks only the added words and strikes nothing through when nothing was removed", () => {
    const d = diffWords("a b c", "a b c, using X.");
    expect(d.some((p) => p.op === "del")).toBe(false);
    expect(join(d, ["add"])).toBe(", using X.");
  });
  it("2. -> 2, using pytorch. highlights only the added text", () => {
    const before = "benchmarked against Meta's Prompt Guard 2.";
    const after = "benchmarked against Meta's Prompt Guard 2, using pytorch.";
    const d = diffWords(before, after);
    expect(d.some((p) => p.op === "del")).toBe(false);          // nothing struck through
    expect(join(d, ["add"])).toBe(", using pytorch");            // only the added words are highlighted
    expect(join(d, ["same"])).toBe(before);                      // the final "." stays unchanged
    expect(join(d, ["same", "add"])).toBe(after);
  });
  it("keeps hyphenated words and decimals whole", () => {
    expect(tokens("scikit-learn 0.905 F1.")).toEqual(["scikit-learn", " ", "0.905", " ", "F1", "."]);
  });
  it("identical text has no changes", () => {
    expect(diffWords("same text", "same text").every((p) => p.op === "same")).toBe(true);
  });
  it("shows a replaced word as del + add", () => {
    const d = diffWords("used sklearn daily", "used scikit-learn daily");
    expect(d.find((p) => p.op === "del")?.text).toBe("sklearn");
    expect(d.find((p) => p.op === "add")?.text).toBe("scikit-learn");
  });
});
