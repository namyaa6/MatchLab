import type { DraftRefusal, DSection, ResumeDraft } from "../types/api";
import * as R from "../lib/resumeDraft";
import AutoArea from "./AutoArea";
import { Badge, Btn } from "./ui";

interface Props { draft: ResumeDraft; base: ResumeDraft; refusals: DraftRefusal[]; onChange: (d: ResumeDraft) => void; disabled?: boolean }

const bare = "w-full min-w-0 rounded-md border border-transparent bg-transparent px-1 py-0.5 hover:border-line focus:border-line focus:bg-card";
const tiny = "link-btn text-xs no-underline px-1 disabled:opacity-30";

function Tools({ onUp, onDown, onRemove, what }: { onUp?: () => void; onDown?: () => void; onRemove?: () => void; what: string }) {
  return (
    <span className="inline-flex shrink-0 items-center" role="group" aria-label={`Change ${what}`}>
      {onUp && <button type="button" className={tiny} onClick={onUp} aria-label={`Move ${what} up`}>↑</button>}
      {onDown && <button type="button" className={tiny} onClick={onDown} aria-label={`Move ${what} down`}>↓</button>}
      {onRemove && <button type="button" className={tiny} onClick={onRemove} aria-label={`Remove ${what}`}>✕</button>}
    </span>
  );
}

function Section({ s, idx, d, base, refusals, onChange, disabled }: { s: DSection; idx: number; d: ResumeDraft; base: ResumeDraft; refusals: DraftRefusal[]; onChange: (d: ResumeDraft) => void; disabled?: boolean }) {
  const orig = base.sections.find((x) => x.id === s.id);
  const edited = R.sectionEdited(s, orig);
  const bad = (iid: string, bid: string | null, field?: string) => refusals.filter((r) => r.item_id === iid && r.bullet_id === bid && (!field || r.field === field));
  return (
    <section className="mt-5" aria-label={s.title}>
      <div className="flex items-center gap-2 border-b border-ink pb-0.5">
        <AutoArea aria-label="Section title" className={`${bare} font-serif text-lg uppercase tracking-wide`} value={s.title} disabled={disabled} onChange={(e) => onChange(R.setSectionTitle(d, s.id, e.target.value))} />
        {edited && <Badge tone="warn">{orig ? "edited" : "added"}</Badge>}
        <button type="button" className={`${tiny} whitespace-nowrap`} disabled={disabled || !edited} onClick={() => onChange(R.resetSection(d, base, s.id))}>{orig ? "Reset section" : "Remove section"}</button>
        <Tools what={`section ${s.title}`} onUp={idx > 0 ? () => onChange(R.moveSection(d, s.id, -1)) : undefined}
          onDown={idx < d.sections.length - 1 ? () => onChange(R.moveSection(d, s.id, 1)) : undefined} onRemove={() => onChange(R.removeSection(d, s.id))} />
      </div>
      {s.items.map((it, ii) => {
        const bi = orig?.items.find((x) => x.id === it.id);
        const headBad = bad(it.id, null);
        return (
          <div key={it.id} className="mt-2">
            {(s.kind !== "skills") && (
              <div className="flex flex-wrap items-start gap-1">
                <AutoArea aria-label="Heading" className={`${bare} min-w-[10rem] flex-[3] font-semibold`} value={it.heading} placeholder={s.kind === "custom" ? "Heading" : ""} disabled={disabled} onChange={(e) => onChange(R.setItemField(d, s.id, it.id, "heading", e.target.value))} />
                <AutoArea aria-label="Details" className={`${bare} min-w-[9rem] flex-[2] text-right text-sm`} value={it.sub} placeholder={s.kind === "custom" ? "Details" : ""} disabled={disabled} onChange={(e) => onChange(R.setItemField(d, s.id, it.id, "sub", e.target.value))} />
                {R.itemEdited(it, bi) && <Badge tone="warn">edited</Badge>}
                {<Tools what={`item ${it.heading || ii + 1}`} onUp={ii > 0 ? () => onChange(R.moveItem(d, s.id, it.id, -1)) : undefined}
                  onDown={ii < s.items.length - 1 ? () => onChange(R.moveItem(d, s.id, it.id, 1)) : undefined} onRemove={() => onChange(R.removeItem(d, s.id, it.id))} />}
              </div>
            )}
            {headBad.map((r, k) => <p key={k} role="alert" className="pl-1 text-xs text-bad">{r.message}</p>)}
            <ul className="mt-0.5 space-y-1">
              {it.bullets.map((b, bidx) => {
                const st = R.bulletState(b, bi);
                const errs = bad(it.id, b.id);
                return (
                  <li key={b.id} className="flex items-start gap-1">
                    {s.kind !== "skills" && <span aria-hidden className="pt-1 text-sm">•</span>}
                    <div className="min-w-0 flex-1">
                      <AutoArea aria-label={s.kind === "skills" ? "Skills, separated by commas" : "Bullet"}
                        className={`${bare} text-sm leading-snug ${errs.length ? "!border-bad" : ""}`} value={b.text} disabled={disabled}
                        onChange={(e) => onChange(R.setBulletText(d, s.id, it.id, b.id, e.target.value))} />
                      {errs.map((r, k) => <p key={k} role="alert" className="pl-1 text-xs text-bad">{r.message}</p>)}
                    </div>
                    {st !== "same" && <Badge tone="warn">{st}</Badge>}
                    {s.kind !== "skills" && <Tools what={`bullet ${bidx + 1}`} onUp={bidx > 0 ? () => onChange(R.moveBullet(d, s.id, it.id, b.id, -1)) : undefined}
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
export default function ResumeEditor({ draft, base, refusals, onChange, disabled }: Props) {
  const h = draft.header;
  const setH = (u: Partial<typeof h>) => onChange({ ...draft, header: { ...h, ...u } });
  return (
    <div className="mx-auto w-full max-w-[794px] rounded-lg border border-line bg-white p-5 shadow-md sm:p-8" aria-label="Resume page">
      <AutoArea aria-label="Your name" className={`${bare} font-serif text-3xl`} placeholder="Your name" value={h.name} disabled={disabled} onChange={(e) => setH({ name: e.target.value })} />
      <div className="mt-1 grid gap-1 sm:grid-cols-3">
        <AutoArea aria-label="Email" className={`${bare} text-sm`} placeholder="Email" value={h.email} disabled={disabled} onChange={(e) => setH({ email: e.target.value })} />
        <AutoArea aria-label="Phone" className={`${bare} text-sm`} placeholder="Phone" value={h.phone} disabled={disabled} onChange={(e) => setH({ phone: e.target.value })} />
        <AutoArea aria-label="Links, separated by commas" className={`${bare} text-sm`} placeholder="Links (comma separated)" value={h.links.join(", ")} disabled={disabled}
          onChange={(e) => setH({ links: e.target.value.split(",").map((x) => x.trimStart()) })} />
      </div>
      {draft.sections.map((s, i) => <Section key={s.id} s={s} idx={i} d={draft} base={base} refusals={refusals} onChange={onChange} disabled={disabled} />)}
      <div className="mt-6"><Btn quiet small arrow={false} disabled={disabled} onClick={() => onChange(R.addSection(draft, R.newId("sec")))}>+ Add a section</Btn></div>
    </div>
  );
}
