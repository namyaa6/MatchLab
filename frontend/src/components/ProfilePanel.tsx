import { useState } from "react";
import type { Profile, ProfilePatch } from "../types/api";

interface Props { profile: Profile; busy: boolean; onSave: (p: Omit<ProfilePatch, "expected_revision" | "request_id">) => void }

/** Minimal profile editor: accept/unaccept skills, confirm a skill is missing, add a skill, set availability. */
export default function ProfilePanel({ profile, busy, onSave }: Props) {
  const [adding, setAdding] = useState("");
  const [avail, setAvail] = useState(profile.availability_from ?? "");
  return (
    <aside className="space-y-2 rounded border border-slate-200 bg-white p-3 text-sm">
      <h2 className="font-semibold">Profile · revision {profile.revision}
        {profile.stale_records > 0 && <span className="ml-2 rounded bg-amber-50 px-2 py-0.5 text-xs text-amber-700 ring-1 ring-amber-200">{profile.stale_records} stale records</span>}
      </h2>
      <ul className="max-h-56 space-y-1 overflow-y-auto">
        {profile.skills.map((s) => (
          <li key={s.name} className="flex items-center justify-between gap-2">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={s.accepted_by_user} disabled={busy}
                onChange={(e) => onSave(e.target.checked ? { accept_skills: [s.name] } : { unaccept_skills: [s.name] })} />
              {s.name}{s.source === "user" && <span className="text-xs text-slate-400">(you)</span>}
            </label>
            <button className="text-xs text-red-600 hover:underline disabled:opacity-40" disabled={busy || profile.confirmed_missing_skills.includes(s.name)}
              onClick={() => onSave({ confirm_missing: [s.name] })}>I don't have this</button>
          </li>
        ))}
      </ul>
      {profile.confirmed_missing_skills.length > 0 && (
        <p className="text-xs text-slate-600">Confirmed missing: {profile.confirmed_missing_skills.map((m) => (
          <button key={m} className="mr-1 underline" disabled={busy} onClick={() => onSave({ unconfirm_missing: [m] })}>{m} ✕</button>))}
        </p>
      )}
      <form className="flex gap-1" onSubmit={(e) => { e.preventDefault(); if (adding.trim()) { onSave({ add_skills: [adding.trim()] }); setAdding(""); } }}>
        <input className="min-w-0 flex-1 rounded border px-2 py-1" placeholder="add a skill you have" value={adding} onChange={(e) => setAdding(e.target.value)} />
        <button className="rounded border px-2" disabled={busy}>Add</button>
      </form>
      <form className="flex gap-1" onSubmit={(e) => { e.preventDefault(); onSave({ fields: { availability_from: avail || null } }); }}>
        <input className="min-w-0 flex-1 rounded border px-2 py-1" placeholder="available from (YYYY-MM)" value={avail} onChange={(e) => setAvail(e.target.value)} />
        <button className="rounded border px-2" disabled={busy}>Set</button>
      </form>
    </aside>
  );
}
