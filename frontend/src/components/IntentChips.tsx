import { useState } from "react";
import type { Constraint } from "../types/api";
import { chipEffect, chipLabel, fromProfile, locationFields, locationValue, type LocationFields, withConfirmed } from "../lib/chips";
import { Badge, Btn } from "./ui";

interface Props { hard: Constraint[]; soft: Constraint[]; onHard: (c: Constraint[]) => void; onSoft: (c: Constraint[]) => void; disabled?: boolean }

function Editor({ c, onSave, onCancel }: { c: Constraint; onSave: (v: unknown) => void; onCancel: () => void }) {
  const v = c.value as any;
  const [val, setVal] = useState<any>(v);
  const [loc, setLoc] = useState<LocationFields>(() => (c.key === "location" ? locationFields(v) : { city: "", remote: false, region: "", onsite: false }));
  const save = () => {
    if (c.key === "location") { const nv = locationValue(loc); if (nv) onSave(nv); return; }
    if (c.key === "types") { if ((val as string[]).length) onSave(val); return; }
    if (c.key === "role_terms") { const t = String(val).split(",").map((x) => x.trim()).filter(Boolean); if (t.length) onSave(t); return; }
    onSave(val);
  };
  return (
    <form className="mt-2 flex flex-wrap items-end gap-2 text-sm" onSubmit={(e) => { e.preventDefault(); save(); }}>
      {c.key === "type" && <label>Type <select value={val} onChange={(e) => setVal(e.target.value)}>
        <option value="internship">Internship</option><option value="full_time">Full-time</option><option value="contract">Contract</option></select></label>}
      {c.key === "min_pay" && <>
        <label>Amount <input type="number" min={1} className="w-28" value={val.amount} onChange={(e) => setVal({ ...val, amount: Number(e.target.value) })} /></label>
        <label>Currency <select value={val.currency ?? ""} onChange={(e) => setVal({ ...val, currency: e.target.value || null })}>
          <option value="">not stated</option><option value="INR">INR</option><option value="USD">USD</option></select></label>
        <label>Per <select value={val.period ?? ""} onChange={(e) => setVal({ ...val, period: e.target.value || null })}>
          <option value="">not stated</option><option value="month">month</option><option value="week">week</option><option value="hour">hour</option><option value="year">year</option></select></label></>}
      {c.key === "location" && <>
        <label>City <input value={loc.city} placeholder="e.g. Pune" onChange={(e) => setLoc({ ...loc, city: e.target.value })} /></label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={loc.remote} onChange={(e) => setLoc({ ...loc, remote: e.target.checked })} />Remote</label>
        {loc.remote && <label>Region <input value={loc.region} placeholder="e.g. India (blank = any)" onChange={(e) => setLoc({ ...loc, region: e.target.value })} /></label>}</>}
      {(c.key === "start_month" || c.key === "available_from") && <label>Month <input type="month" value={val} onChange={(e) => setVal(e.target.value)} /></label>}
      {c.key === "role_terms" && <label>Words (comma separated) <input value={Array.isArray(val) ? val.join(", ") : val} onChange={(e) => setVal(e.target.value)} /></label>}
      {c.key === "types" && <fieldset className="flex flex-wrap gap-3"><legend className="sr-only">Job types</legend>
        {[["internship", "Internship"], ["full_time", "Full-time"], ["contract", "Contract"]].map(([id, l]) => (
          <label key={id} className="flex items-center gap-2"><input type="checkbox" checked={(val as string[]).includes(id)}
            onChange={() => setVal((val as string[]).includes(id) ? (val as string[]).filter((x) => x !== id) : [...val, id])} />{l}</label>))}</fieldset>}
      {["pay", "company", "open_only"].includes(c.key) && <span className="muted">Nothing to edit here. {c.key === "company" ? "Change it under Your search on the Profile page, or remove it." : "Remove it if you don't need it."}</span>}
      {!["pay", "company", "open_only"].includes(c.key) && <Btn small arrow={false}>Save</Btn>}
      <Btn small quiet arrow={false} type="button" onClick={onCancel}>Cancel</Btn>
    </form>
  );
}

function Chip({ c, onChange, onRemove, disabled }: { c: Constraint; onChange: (c: Constraint) => void; onRemove: () => void; disabled?: boolean }) {
  const [editing, setEditing] = useState(false);
  const soft = !c.hard;
  return (
    <li className="card !p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-[12rem] flex-1">
          <p className="font-medium">{chipLabel(c)}{fromProfile(c) && <span className="chip ml-2 align-middle">From your profile</span>}</p>
          <p className="muted text-xs">{chipEffect(c)}</p>
        </div>
        <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
          {soft ? <Badge>Preference</Badge> : c.confirmed_by_user ? <Badge tone="ok">Confirmed</Badge> : <Badge tone="warn">Suggested</Badge>}
          {!soft && <Btn small quiet arrow={false} disabled={disabled} aria-pressed={c.confirmed_by_user} onClick={() => onChange(withConfirmed(c, !c.confirmed_by_user))}>
            {c.confirmed_by_user ? "Unconfirm" : "Confirm"}</Btn>}
          <Btn small quiet arrow={false} disabled={disabled} onClick={() => setEditing(!editing)}>{editing ? "Close" : "Edit"}</Btn>
          <Btn small quiet arrow={false} disabled={disabled} aria-label={`Remove: ${chipLabel(c)}`} onClick={onRemove}>Remove</Btn>
        </div>
      </div>
      {editing && <Editor c={c} onCancel={() => setEditing(false)} onSave={(value) => { onChange({ ...c, value, confirmed_by_user: false, source: null }); setEditing(false);   // an edited chip is the user's own now
           }} />}
    </li>
  );
}

/** Parsed constraints as editable chips. Hard ones are only "Suggested" until confirmed; editing one un-confirms it. */
export default function IntentChips({ hard, soft, onHard, onSoft, disabled }: Props) {
  return (
    <ul className="space-y-2" aria-label="What we understood from your search">
      {hard.map((c, i) => <Chip key={c.key + i} c={c} disabled={disabled} onChange={(n) => onHard(hard.map((x, k) => (k === i ? n : x)))} onRemove={() => onHard(hard.filter((_, k) => k !== i))} />)}
      {soft.map((c, i) => <Chip key={c.key + i} c={c} disabled={disabled} onChange={(n) => onSoft(soft.map((x, k) => (k === i ? n : x)))} onRemove={() => onSoft(soft.filter((_, k) => k !== i))} />)}
      {hard.length + soft.length === 0 && <li className="muted text-sm">Nothing specific was found in your sentence, so every open role is considered.</li>}
    </ul>
  );
}
