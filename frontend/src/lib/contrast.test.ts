import { describe, expect, it } from "vitest";
// @ts-ignore node built-ins (the Vite plugin pipeline returns processed CSS for ?raw, so read the file directly)
import { readFileSync } from "node:fs";
const css: string = readFileSync(new URL("../index.css", import.meta.url), "utf-8");

const vars: Record<string, string> = {};
for (const m of css.matchAll(/--([a-z-]+):\s*(#[0-9a-fA-F]{6})/g)) vars[m[1]] = m[2];
const lum = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a: string, b: string) => { const [x, y] = [lum(vars[a]), lum(vars[b])].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

describe("WCAG AA contrast (4.5:1 for text) from the CSS tokens", () => {
  it("defines the specified tokens once", () => {
    expect(vars).toMatchObject({ page: "#f4f0e6", band: "#ece6da", card: "#fbf9f4", ink: "#231d17", muted: "#6b6258", line: "#ddd5c6", accent: "#2f5d50", highlight: "#f6e7a8" });
  });
  for (const fg of ["ink", "muted", "accent"]) for (const bg of ["page", "card", "band"])
    it(`${fg} on ${bg}`, () => { expect(ratio(fg, bg)).toBeGreaterThanOrEqual(4.5); });
  it("button text (page on ink) and nav active", () => { expect(ratio("page", "ink")).toBeGreaterThanOrEqual(4.5); });
  it("ink on highlight", () => { expect(ratio("ink", "highlight")).toBeGreaterThanOrEqual(4.5); });
  for (const t of ["ok", "warn", "bad", "neutral"]) it(`${t} text on its tint`, () => { expect(ratio(t, `${t}-bg`)).toBeGreaterThanOrEqual(4.5); });
  it("status text on cards too", () => { for (const t of ["ok", "warn", "bad"]) expect(ratio(t, "card")).toBeGreaterThanOrEqual(4.5); });
});
