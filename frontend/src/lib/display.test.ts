import { describe, expect, it } from "vitest";
import { displayList, displayName, displayRequirement } from "./display";

describe("display-name casing (display only)", () => {
  it("cases known tools", () => {
    const m: Record<string, string> = { pytorch: "PyTorch", "scikit-learn": "scikit-learn", fastapi: "FastAPI", "node.js": "Node.js",
      "hugging face": "Hugging Face", lightgbm: "LightGBM" };
    for (const [k, v] of Object.entries(m)) expect(displayName(k)).toBe(v);
  });
  it("leaves unknown names unchanged and does not mutate input", () => {
    const s = "some-new-tool"; expect(displayName(s)).toBe(s);
  });
  it("formats lists and any-of requirements", () => {
    expect(displayList(["pytorch", "fastapi"])).toBe("PyTorch, FastAPI");
    expect(displayRequirement("Any one of pytorch, tensorflow")).toBe("Any one of PyTorch, TensorFlow");
  });
});
