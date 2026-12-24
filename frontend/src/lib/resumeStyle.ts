import type { CSSProperties } from "react";
import type { ResumeStyle, StyleFont } from "../types/api";

/** 1 point = 4/3 CSS pixels, so a page drawn 794px wide is A4 at 96 dpi: the preview and the export share one scale. */
export const PX = 96 / 72;
const px = (pt: number) => `${Math.round(pt * PX * 100) / 100}px`;

const SERIF = /times|georgia|garamond|palatino|cambria|serif|minion|book|merriweather|lora|playfair/i;
const MONO = /courier|mono|consolas|menlo/i;
/** The family the style names first, then the closest kind that every computer has (the same idea as the PDF/Word mapping). */
export function fontStack(family: string): string {
  const kind = MONO.test(family) && !/sans/i.test(family) ? "mono" : SERIF.test(family) && !/sans/i.test(family) ? "serif" : "sans";
  const tail = { sans: 'Arial, Helvetica, "Inter Variable", sans-serif', serif: '"Times New Roman", Times, serif', mono: '"Courier New", monospace' }[kind];
  return `"${family}", ${tail}`;
}

export function fontCss(f: StyleFont): CSSProperties {
  return { fontFamily: fontStack(f.font), fontWeight: f.bold ? 700 : 400, fontStyle: f.italic ? "italic" : "normal", fontSize: px(f.size), color: f.color };
}

export const caseCss = (c: string): CSSProperties["textTransform"] => (c === "upper" ? "uppercase" : c === "title" ? "capitalize" : "none");

export interface PreviewStyles {
  page: CSSProperties; name: CSSProperties; contact: CSSProperties; link: CSSProperties; heading: CSSProperties;
  item: CSSProperties; sub: CSSProperties; body: CSSProperties; bullet: CSSProperties; bulletBox: CSSProperties;
  tagline: CSSProperties; skillLabel: CSSProperties; skillValue: CSSProperties; usedLabel: CSSProperties; usedValue: CSSProperties;
  topBands: CSSProperties[]; bottomBands: CSSProperties[]; bulletChar: string; itemGap: string; usedSep: string;
}

/** CSS for the on-screen page, taken from the same style values the PDF and Word exports use. */
export function previewStyles(s: ResumeStyle): PreviewStyles {
  const band = (b: ResumeStyle["bands"][number]): CSSProperties => ({
    position: "absolute", left: 0, right: 0, height: px(b.height), background: b.color, ...(b.edge === "top" ? { top: px(b.offset) } : { bottom: px(b.offset) }),
  });
  const topBand = Math.max(0, ...s.bands.filter((b) => b.edge === "top").map((b) => b.offset + b.height));
  const botBand = Math.max(0, ...s.bands.filter((b) => b.edge === "bottom").map((b) => b.offset + b.height));
  const sq = s.bullet.shape === "square";
  return {
    page: { paddingLeft: px(s.page.margin_left), paddingRight: px(s.page.margin_right), paddingTop: px(Math.max(s.page.margin_top, topBand + 4)), paddingBottom: px(Math.max(s.page.margin_bottom, botBand + 6)), position: "relative", overflow: "hidden" },
    name: { ...fontCss(s.name), textAlign: s.name.align, lineHeight: 1.12 },
    contact: { ...fontCss(s.contact), textAlign: s.name.align },
    link: { color: s.contact.link_color, fontWeight: s.contact.link_bold ? 700 : 400 },
    heading: { ...fontCss(s.heading), textTransform: caseCss(s.heading.case), marginTop: px(s.heading.space_before + 2),
      borderBottom: s.heading.rule ? `${px(s.heading.rule.thickness)} solid ${s.heading.rule.color}` : "none", paddingBottom: px(s.heading.space_after) },
    tagline: { ...fontCss(s.tagline), textAlign: s.name.align },
    skillLabel: fontCss(s.skill_label.label), skillValue: fontCss(s.skill_label.value),
    usedLabel: fontCss(s.used.label), usedValue: fontCss(s.used.value),
    item: { ...fontCss(s.item) },
    sub: { ...fontCss(s.sub), textAlign: s.sub.align === "right" ? "right" : "left" },
    body: { ...fontCss(s.body), lineHeight: px(s.body.leading) },
    bullet: { color: s.bullet.color, fontSize: px(s.body.size) },
    bulletBox: sq ? { display: "inline-block", width: px(s.bullet.size), height: px(s.bullet.size), background: s.bullet.color, marginTop: px(s.body.leading * 0.8 - s.bullet.rise - s.bullet.size / 2) } : {},
    topBands: s.bands.filter((b) => b.edge === "top").map(band),
    bottomBands: s.bands.filter((b) => b.edge === "bottom").map(band),
    bulletChar: sq ? "" : s.bullet.char,
    itemGap: px(s.item_gap),
    usedSep: s.used.separator,
  };
}

/** Split text into (piece, bold) the same way the exports do: only phrases that really occur in the text are bold. */
export function boldSegments(text: string, phrases: string[]): { text: string; bold: boolean }[] {
  const mask = new Array<boolean>(text.length).fill(false);
  for (const ph of new Set(phrases.filter(Boolean))) {
    let at = text.indexOf(ph);
    while (at !== -1) { for (let i = at; i < at + ph.length; i++) mask[i] = true; at = text.indexOf(ph, at + ph.length); }
  }
  const out: { text: string; bold: boolean }[] = [];
  [...text].forEach((ch, i) => { const last = out[out.length - 1]; if (last && last.bold === mask[i]) last.text += ch; else out.push({ text: ch, bold: mask[i] }); });
  return out;
}
export const joinValues = (items: string[], sep: string): string => items.filter((x) => x.trim()).join(sep === "," ? ", " : ` ${sep} `);
