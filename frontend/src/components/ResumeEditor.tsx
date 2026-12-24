import type { DraftRefusal, DSection, ResumeDraft, ResumeStyle } from "../types/api";
import { previewStyles, type PreviewStyles } from "../lib/resumeStyle";
import * as R from "../lib/resumeDraft";
import AutoArea from "./AutoArea";
import BoldAware from "./BoldAware";
import { joinValues } from "../lib/resumeStyle";
import { Badge, Btn } from "./ui";

interface Props { draft: ResumeDraft; base: ResumeDraft; refusals: DraftRefusal[]; onChange: (d: ResumeDraft) => void; disabled?: boolean; style?: ResumeStyle | null }

const bare = "w-full min-w-0 rounded-md border border-transparent bg-transparent px-1 py-0.5 hover:border-line focus:border-line focus:bg-card";
/** Width of the right-hand details box (dates, institution): sized to its text so a date range stays on one line. Capped, so a very long one still wraps. */
export const detailsWidth = (t: string): string => `${Math.min(Math.max(t.length + 2, 12), 38)}ch`;
const tiny = "link-btn text-xs no-underline px-1 disabled:opacity-30";

function Tools({ onUp, onDown, onRemove, what, className = "" }: { onUp?: () => void; onDown?: () => void; onRemove?: () => void; what: string; className?: string }) {
  return (
    <span className={`inline-flex shrink-0 items-center ${className}`} role="group" aria-label={`Change ${what}`}>
      {onUp && <button type="button" className={tiny} onClick={onUp} aria-label={`Move ${what} up`}>↑</button>}
      {onDown && <button type="button" className={tiny} onClick={onDown} aria-label={`Move ${what} down`}>↓</button>}
      {onRemove && <button type="button" className={tiny} onClick={onRemove} aria-label={`Remove ${what}`}>✕</button>}
    </span>
  );
}

function Section({ s, idx, d, base, refusals, onChange, disabled, ps }: { s: DSection; idx: number; d: ResumeDraft; base: ResumeDraft; refusals: DraftRefusal[]; onChange: (d: ResumeDraft) => void; disabled?: boolean; ps: PreviewStyles | null }) {
  const { marginTop, borderBottom, paddingBottom, ...headFont } = ps?.heading ?? {};
  const plainKind = s.kind === "skills" || s.kind === "summary";     // one text per item, no heading / date boxes
  const orig = base.sections.find((x) => x.id === s.id);
  const edited = R.sectionEdited(s, orig);
  const bad = (iid: string, bid: string | null, field?: string) => refusals.filter((r) => r.item_id === iid && r.bullet_id === bid && (!field || r.field === field));
  return (
    <section className={ps ? "" : "mt-5"} style={ps ? { marginTop } : undefined} aria-label={s.title}>
      <div className={`flex items-center gap-2 ${ps ? "" : "border-b border-ink pb-0.5"}`} style={ps ? { borderBottom, paddingBottom } : undefined}>
        <AutoArea aria-label="Section title" className={`${bare} ${ps ? "" : "font-serif text-lg uppercase tracking-wide"}`} style={ps ? headFont : undefined} value={s.title} disabled={disabled} onChange={(e) => onChange(R.setSectionTitle(d, s.id, e.target.value))} />
        {edited && <Badge tone="warn">{orig ? "edited" : "added"}</Badge>}
        <button type="button" className={`${tiny} whitespace-nowrap`} disabled={disabled || !edited} onClick={() => onChange(R.resetSection(d, base, s.id))}>{orig ? "Reset section" : "Remove section"}</button>
        <Tools what={`section ${s.title}`} onUp={idx > 0 ? () => onChange(R.moveSection(d, s.id, -1)) : undefined}
          onDown={idx < d.sections.length - 1 ? () => onChange(R.moveSection(d, s.id, 1)) : undefined} onRemove={() => onChange(R.removeSection(d, s.id))} />
      </div>
      {s.items.map((it, ii) => {
        const bi = orig?.items.find((x) => x.id === it.id);
        const headBad = bad(it.id, null);
        return (
          <div key={it.id} className={ps ? "" : "mt-2"} style={ps ? { marginTop: ps.itemGap } : undefined}>
            {!plainKind && (
              <div className="flex flex-wrap items-start gap-1">
                <AutoArea aria-label="Heading" className={`${bare} min-w-[8rem] flex-1 basis-40 ${ps ? "" : "font-semibold"}`} style={ps?.item} value={it.heading} placeholder={s.kind === "custom" ? "Heading" : ""} disabled={disabled} onChange={(e) => onChange(R.setItemField(d, s.id, it.id, "heading", e.target.value))} />
                <AutoArea aria-label="Details" style={{ width: detailsWidth(it.sub), ...(ps?.sub ?? {}) }} className={`${bare} max-w-full flex-none ${ps ? "" : "text-right text-sm"}`} value={it.sub} placeholder={s.kind === "custom" ? "Details" : ""} disabled={disabled} onChange={(e) => onChange(R.setItemField(d, s.id, it.id, "sub", e.target.value))} />
                {R.itemEdited(it, bi) && <Badge tone="warn">edited</Badge>}
                {<Tools className="ml-2" what={`item ${it.heading || ii + 1}`} onUp={ii > 0 ? () => onChange(R.moveItem(d, s.id, it.id, -1)) : undefined}
                  onDown={ii < s.items.length - 1 ? () => onChange(R.moveItem(d, s.id, it.id, 1)) : undefined} onRemove={() => onChange(R.removeItem(d, s.id, it.id))} />}
              </div>
            )}
            {headBad.map((r, k) => <p key={k} role="alert" className="pl-1 text-xs text-bad">{r.message}</p>)}
            {s.kind !== "skills" && s.kind !== "summary" && it.skills_used.length > 0 && (
              <div className="flex items-start gap-1" style={ps?.usedValue}>
                <span style={ps?.usedLabel} className="whitespace-nowrap pt-0.5">Skills used:</span>
                <AutoArea aria-label="Skills used, separated by commas" className={`${bare} ${ps ? "" : "text-xs"}`} style={ps?.usedValue} disabled={disabled}
                  value={ps ? joinValues(it.skills_used, ps.usedSep) : it.skills_used.join(", ")}
                  onChange={(e) => onChange(R.setSkillsUsed(d, s.id, it.id, e.target.value.replace(/\s·\s/g, ", ").replace(/\s•\s/g, ", ").replace(/\s\|\s/g, ", ")))} />
              </div>
            )}
            <ul className="mt-0.5 space-y-1">
              {it.bullets.map((b, bidx) => {
                const st = R.bulletState(b, bi);
                const errs = bad(it.id, b.id);
                return (
                  <li key={b.id} className="flex items-start gap-1">
                    {!plainKind && (ps?.bulletBox && ps.bulletChar === "" ? <span aria-hidden className="shrink-0" style={{ ...ps.bulletBox, marginLeft: "0.2rem", marginRight: "0.15rem" }} /> : <span aria-hidden className="pt-1 text-sm" style={ps?.bullet}>{ps ? ps.bulletChar : "•"}</span>)}
                    {s.kind === "skills" && it.heading && (
                      <span className="flex shrink-0 items-start pt-0.5" style={ps?.skillLabel}>
                        <AutoArea aria-label="Category" className={`${bare} !w-auto`} style={{ ...ps?.skillLabel, width: `${Math.max(it.heading.length, 4) + 1}ch` }} value={it.heading} disabled={disabled}
                          onChange={(e) => onChange(R.setItemField(d, s.id, it.id, "heading", e.target.value))} />:
                      </span>
                    )}
                    <div className="min-w-0 flex-1">
                      <BoldAware aria-label={s.kind === "skills" ? "Skills, separated by commas" : s.kind === "summary" ? "Summary" : "Bullet"} bold={b.bold}
                        className={`${bare} ${ps ? "" : "text-sm leading-snug"} ${errs.length ? "!border-bad" : ""}`} style={s.kind === "skills" && it.heading ? { ...ps?.body, ...ps?.skillValue } : ps?.body} value={b.text} disabled={disabled}
                        placeholder={s.kind === "summary" ? "Optional: a short summary in your own words" : undefined}
                        onChange={(e) => onChange(R.setBulletText(d, s.id, it.id, b.id, e.target.value))} />
                      {errs.map((r, k) => <p key={k} role="alert" className="pl-1 text-xs text-bad">{r.message}</p>)}
                    </div>
                    {st !== "same" && <Badge tone="warn">{st}</Badge>}
                    {!plainKind && <Tools what={`bullet ${bidx + 1}`} onUp={bidx > 0 ? () => onChange(R.moveBullet(d, s.id, it.id, b.id, -1)) : undefined}
                      onDown={bidx < it.bullets.length - 1 ? () => onChange(R.moveBullet(d, s.id, it.id, b.id, 1)) : undefined} onRemove={() => onChange(R.removeBullet(d, s.id, it.id, b.id))} />}
                  </li>
                );
              })}
            </ul>
            {(s.kind === "experience" || s.kind === "projects" || s.kind === "custom") && (
              <button type="button" className={`${tiny} ml-3 mt-0.5`} disabled={disabled} onClick={() => onChange(R.addBullet(d, s.id, it.id, R.newId("b")))}>+ Add bullet</button>
            )}
          </div>
        );
      })}
      {s.kind === "custom" && <button type="button" className={`${tiny} mt-1`} disabled={disabled} onClick={() => onChange(R.addItem(d, s.id, R.newId("i")))}>+ Add item</button>}
    </section>
  );
}

/** A page-shaped editor: what you see is laid out like the exported resume. Everything is editable in place. */
export default function ResumeEditor({ draft, base, refusals, onChange, disabled, style }: Props) {
  const ps = style ? previewStyles(style) : null;     // same colours, headings and bullets as the PDF / Word export
  const h = draft.header;
  const setH = (u: Partial<typeof h>) => onChange({ ...draft, header: { ...h, ...u } });
  return (
    <div className={`mx-auto w-full max-w-[794px] rounded-lg border border-line bg-white shadow-md ${ps ? "" : "p-5 sm:p-8"}`} style={ps?.page} aria-label="Resume page">
      {ps && [...ps.topBands, ...ps.bottomBands].map((b, k) => <div key={k} aria-hidden style={b} />)}
      <AutoArea aria-label="Your name" className={`${bare} ${ps ? "" : "font-serif text-3xl"}`} style={ps?.name} placeholder="Your name" value={h.name} disabled={disabled} onChange={(e) => setH({ name: e.target.value })} />
      <AutoArea aria-label="Tagline" className={`${bare} ${ps ? "" : "text-lg"}`} style={ps?.tagline} placeholder="Tagline, e.g. the role you want (optional)" value={h.tagline} disabled={disabled} onChange={(e) => setH({ tagline: e.target.value })} />
      <AutoArea aria-label="Location" className={`${bare} ${ps ? "" : "text-sm"}`} style={ps?.contact} placeholder="Location (optional)" value={h.location} disabled={disabled} onChange={(e) => setH({ location: e.target.value })} />
      <div className="mt-1 grid gap-1 sm:grid-cols-3">
        <AutoArea aria-label="Email" className={`${bare} ${ps ? "" : "text-sm"}`} style={ps?.contact} placeholder="Email" value={h.email} disabled={disabled} onChange={(e) => setH({ email: e.target.value })} />
        <AutoArea aria-label="Phone" className={`${bare} ${ps ? "" : "text-sm"}`} style={ps?.contact} placeholder="Phone" value={h.phone} disabled={disabled} onChange={(e) => setH({ phone: e.target.value })} />
        <AutoArea aria-label="Links, separated by commas" className={`${bare} ${ps ? "" : "text-sm"}`} style={ps ? { ...ps.contact, ...ps.link } : undefined} placeholder="Links (comma separated)" value={h.links.join(", ")} disabled={disabled}
          onChange={(e) => setH({ links: e.target.value.split(",").map((x) => x.trimStart()) })} />
      </div>
      {draft.sections.map((s, i) => <Section key={s.id} s={s} idx={i} d={draft} base={base} refusals={refusals} onChange={onChange} disabled={disabled} ps={ps} />)}
      <div className="mt-6"><Btn quiet small arrow={false} disabled={disabled} onClick={() => onChange(R.addSection(draft, R.newId("sec")))}>+ Add a section</Btn></div>
    </div>
  );
}
