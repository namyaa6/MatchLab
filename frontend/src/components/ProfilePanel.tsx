import { useState } from "react";
import { matchingPick, QUICK_PICKS, quickPickMonth } from "../lib/availability";
import { displayName } from "../lib/display";
import type { Profile } from "../types/api";
import { buildPatch, changeCount, draftFrom, type PatchBody } from "./draft";
import { Btn } from "./ui";

interface Props { profile: Profile; busy: boolean; onApply: (p: PatchBody) => void }

/** Skills + availability editor. Everything here edits a DRAFT; one "Apply changes" saves once (one new revision). */
export default function ProfilePanel({ profile, busy, onApply }: Props) {
  const [draft, setDraft] = useState(() => draftFrom(profile));
  const [adding, setAdding] = useState("");
  const patch = buildPatch(profile, draft);
  const n = changeCount(patch);
  const set = (u: Partial<typeof draft>) => setDraft((d) => ({ ...d, ...u }));
  const markMissing = (name: string) => set({ missing: [...new Set([...draft.missing, name])] });
  const undo = (name: string) => set({ missing: draft.missing.filter((m) => m !== name) });
  const addSkill = () => { const v = adding.trim(); if (v && !draft.added.includes(v)) set({ added: [...draft.added, v] }); setAdding(""); };
  const tickAll = (v: boolean) => set({ accepted: Object.fromEntries(profile.skills.map((s) => [s.name, v])) });

  return (
    <div className="space-y-5">
      <section className="card space-y-3" aria-label="Your skills">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-2xl">Your skills</h2>
          <span className="flex gap-2">
            <Btn quiet small arrow={false} disabled={busy} onClick={() => tickAll(true)}>Accept all</Btn>
            <Btn quiet small arrow={false} disabled={busy} onClick={() => tickAll(false)}>Reject all</Btn>
          </span>
        </div>
        <p className="muted text-sm">Tick the skills you can show evidence for (accept) and untick the rest (reject). Nothing is saved until you press “Apply changes”.</p>
        {profile.skills.length === 0 && <p className="muted text-sm">No skills found yet. Add the ones you have below.</p>}
        <ul className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
          {profile.skills.map((s) => (
            <li key={s.name} className="flex flex-wrap items-center justify-between gap-2 py-1">
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={draft.accepted[s.name] ?? false} disabled={busy}
                  onChange={(e) => set({ accepted: { ...draft.accepted, [s.name]: e.target.checked } })} />
                {displayName(s.name)}{s.source === "user" && <span className="muted text-xs">(you)</span>}
              </label>
              <button className="link-btn text-xs" title="Confirm you do not have this skill. It is then shown as missing instead of unknown."
                disabled={busy || draft.missing.includes(s.name)} onClick={() => markMissing(s.name)}>I don't have this</button>
            </li>
          ))}
          {draft.added.map((a) => (
            <li key={"add" + a} className="flex items-center justify-between gap-2 py-1 text-ok">
              <span>{displayName(a)} <span className="text-xs">(new)</span></span>
              <button className="link-btn text-xs" onClick={() => set({ added: draft.added.filter((x) => x !== a) })}>Remove</button>
            </li>
          ))}
        </ul>

        {draft.missing.length > 0 && (
          <div className="rounded-xl bg-bad-bg p-3">
            <p className="text-sm font-medium text-bad">Confirmed missing</p>
            <ul className="mt-1 space-y-1">
              {draft.missing.map((m) => (
                <li key={m} className="flex items-center justify-between gap-2 text-sm">
                  <span>{displayName(m)}{!profile.confirmed_missing_skills.includes(m) && <span className="muted ml-1">(not saved yet)</span>}</span>
                  <Btn quiet small arrow={false} disabled={busy} onClick={() => undo(m)}>Undo</Btn>
                </li>
              ))}
            </ul>
            <p className="muted mt-1 text-xs">Undo takes it back out of “missing”. It is then judged only by your evidence.</p>
          </div>
        )}

        <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); addSkill(); }}>
          <label className="min-w-0 flex-1"><span className="sr-only">Add a skill you have</span>
            <input className="w-full" placeholder="Add a skill you have" value={adding} onChange={(e) => setAdding(e.target.value)} /></label>
          <Btn quiet arrow={false} disabled={busy || !adding.trim()}>Add</Btn>
        </form>
      </section>

      <section className="card space-y-2" aria-label="Availability">
        <h2 className="text-2xl">Availability</h2>
        <p className="muted text-sm">When can you start? Roles that start before this are flagged. Picking one fills in the month below; it is saved with “Apply changes”.</p>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Availability quick picks">
          {QUICK_PICKS.map((p) => (
            <button key={p} type="button" aria-pressed={matchingPick(draft.availability) === p} disabled={busy}
              className={`chip cursor-pointer ${matchingPick(draft.availability) === p ? "!bg-ink !text-page" : ""}`}
              onClick={() => set({ availability: quickPickMonth(p) })}>{p}</button>
          ))}
        </div>
        <label className="block space-y-1"><span className="muted text-sm">Or an exact month</span>
          <input className="block w-44" type="month" value={draft.availability} onChange={(e) => set({ availability: e.target.value })} /></label>
      </section>

      <div className="flex flex-wrap items-center gap-3">
        <Btn disabled={busy || n === 0} onClick={() => onApply(patch)}>Apply changes{n > 0 ? ` (${n})` : ""}</Btn>
        <Btn quiet arrow={false} disabled={busy || n === 0} onClick={() => { setDraft(draftFrom(profile)); setAdding(""); }}>Discard</Btn>
        {n === 0 && <span className="muted text-sm">No changes to save.</span>}
      </div>

      <details className="muted text-xs">
        <summary className="cursor-pointer">Advanced</summary>
        <p className="mt-1">Profile revision {profile.revision}
          {profile.stale_records > 0 && ` · ${profile.stale_records} stale match record${profile.stale_records === 1 ? "" : "s"} (older results are kept for one revision, then deleted)`}
        </p>
      </details>
    </div>
  );
}
