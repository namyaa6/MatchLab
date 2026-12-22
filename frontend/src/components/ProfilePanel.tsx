import { useState } from "react";
import type { Profile } from "../types/api";
import { buildPatch, changeCount, draftFrom, type PatchBody } from "./draft";

interface Props { profile: Profile; busy: boolean; onApply: (p: PatchBody) => void }

/** Profile editor. Everything here edits a DRAFT; one "Apply changes" saves once (one new revision). */
export default function ProfilePanel({ profile, busy, onApply }: Props) {
  const [draft, setDraft] = useState(() => draftFrom(profile));
  const [adding, setAdding] = useState("");
  const patch = buildPatch(profile, draft);
  const n = changeCount(patch);
  const set = (u: Partial<typeof draft>) => setDraft((d) => ({ ...d, ...u }));
  const markMissing = (name: string) => set({ missing: [...new Set([...draft.missing, name])] });
  const undo = (name: string) => set({ missing: draft.missing.filter((m) => m !== name) });
  const addSkill = () => { const v = adding.trim(); if (v && !draft.added.includes(v)) set({ added: [...draft.added, v] }); setAdding(""); };

  return (
    <aside className="space-y-2 rounded border border-slate-200 bg-white p-3 text-sm">
      <h2 className="font-semibold">Your skills</h2>
      <p className="text-xs text-slate-500">Tick what you can show evidence for. Changes are a draft until you click Apply changes.</p>
      <ul className="max-h-56 space-y-1 overflow-y-auto">
        {profile.skills.map((s) => (
          <li key={s.name} className="group flex items-center justify-between gap-2">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={draft.accepted[s.name] ?? false} disabled={busy}
                onChange={(e) => set({ accepted: { ...draft.accepted, [s.name]: e.target.checked } })} />
              {s.name}{s.source === "user" && <span className="text-xs text-slate-400">(you)</span>}
            </label>
            <button title="Confirm you do not have this skill (it is then shown as missing, not unknown)"
              className="text-xs text-red-600 opacity-0 transition-opacity hover:underline focus:opacity-100 group-hover:opacity-100 disabled:opacity-40"
              disabled={busy || draft.missing.includes(s.name)} onClick={() => markMissing(s.name)}>I don't have this…</button>
          </li>
        ))}
        {draft.added.map((a) => (
          <li key={"add" + a} className="flex items-center justify-between gap-2 text-emerald-700">
            <span>{a} <span className="text-xs">(new)</span></span>
            <button className="text-xs underline" onClick={() => set({ added: draft.added.filter((x) => x !== a) })}>Remove</button>
          </li>
        ))}
      </ul>

      {draft.missing.length > 0 && (
        <div className="rounded bg-red-50 p-2">
          <p className="text-xs font-medium text-red-800">Confirmed missing</p>
          <ul className="mt-1 space-y-1">
            {draft.missing.map((m) => (
              <li key={m} className="flex items-center justify-between text-xs">
                <span>{m}{!profile.confirmed_missing_skills.includes(m) && <span className="ml-1 text-slate-500">(not saved yet)</span>}</span>
                <button className="rounded border border-red-300 bg-white px-2 py-0.5 text-red-700 hover:bg-red-100" disabled={busy} onClick={() => undo(m)}>Undo</button>
              </li>
            ))}
          </ul>
          <p className="mt-1 text-xs text-slate-500">Undo takes it back out of "missing"; it is then judged only by your evidence.</p>
        </div>
      )}

      <form className="flex gap-1" onSubmit={(e) => { e.preventDefault(); addSkill(); }}>
        <input className="min-w-0 flex-1 rounded border px-2 py-1" placeholder="add a skill you have" value={adding} onChange={(e) => setAdding(e.target.value)} />
        <button className="rounded border px-2" disabled={busy}>Add</button>
      </form>
      <label className="flex items-center gap-1 text-xs text-slate-600">Available from
        <input className="min-w-0 flex-1 rounded border px-2 py-1 text-sm" placeholder="YYYY-MM" value={draft.availability} onChange={(e) => set({ availability: e.target.value })} />
      </label>

      <div className="flex items-center gap-2 pt-1">
        <button className="rounded bg-indigo-600 px-3 py-1 text-white disabled:opacity-40" disabled={busy || n === 0} onClick={() => onApply(patch)}>
          Apply changes{n > 0 ? ` (${n})` : ""}
        </button>
        <button className="rounded border px-3 py-1 disabled:opacity-40" disabled={busy || n === 0} onClick={() => { setDraft(draftFrom(profile)); setAdding(""); }}>Discard</button>
      </div>

      <details className="text-xs text-slate-500">
        <summary className="cursor-pointer">Advanced</summary>
        <p className="mt-1">Profile revision {profile.revision}
          {profile.stale_records > 0 && ` · ${profile.stale_records} stale match record${profile.stale_records === 1 ? "" : "s"} (older results kept for one revision, then deleted)`}
        </p>
      </details>
    </aside>
  );
}
