import { useEffect, useState } from "react";
import { getPrefOptions, getPrefs, savePrefs } from "../api/client";
import { addUnique, EMPTY_PREFS, samePrefs, toggle, yearlyText } from "../lib/prefs";
import type { Opt, PrefOptions, Prefs } from "../types/api";
import { Btn, ErrorBox, Loading, Notice } from "./ui";

/** A multi-select group of toggle chips. Empty selection = "no preference". */
function Pick({ label, options, value, onChange }: { label: string; options: Opt[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <fieldset className="space-y-2">
      <legend className="eyebrow">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((o) => (
          <button key={o.id} type="button" aria-pressed={value.includes(o.id)} onClick={() => onChange(toggle(value, o.id))}
            className={`chip cursor-pointer !px-3 !py-1 ${value.includes(o.id) ? "!bg-ink !text-page" : ""}`}>{o.label}</button>
        ))}
      </div>
    </fieldset>
  );
}

/** Free-text chips (roles, cities) with an "add your own" box. */
function Tags({ label, value, onChange, placeholder, suggestions = [] }: { label: string; value: string[]; onChange: (v: string[]) => void; placeholder: string; suggestions?: string[] }) {
  const [text, setText] = useState("");
  const add = (v: string) => { onChange(addUnique(value, v)); setText(""); };
  const shown = [...value, ...suggestions.filter((s) => !value.some((v) => v.toLowerCase() === s.toLowerCase()))];
  return (
    <fieldset className="space-y-2">
      <legend className="eyebrow">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {shown.map((t) => {
          const on = value.some((v) => v.toLowerCase() === t.toLowerCase());
          return <button key={t} type="button" aria-pressed={on} onClick={() => onChange(on ? value.filter((v) => v.toLowerCase() !== t.toLowerCase()) : addUnique(value, t))}
            className={`chip cursor-pointer !px-3 !py-1 ${on ? "!bg-ink !text-page" : ""}`}>{t}</button>;
        })}
      </div>
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); add(text); }}>
        <label className="min-w-0 flex-1"><span className="sr-only">{placeholder}</span>
          <input className="w-full" value={text} placeholder={placeholder} onChange={(e) => setText(e.target.value)} /></label>
        <Btn quiet small arrow={false} disabled={!text.trim()}>Add</Btn>
      </form>
    </fieldset>
  );
}

/** "Your search": saved search preferences. Optional; they are suggestions on Discover and never create a profile revision. */
export default function PreferencesPanel({ cand }: { cand: string }) {
  const [opts, setOpts] = useState<PrefOptions | null>(null);
  const [saved, setSaved] = useState<Prefs | null>(null);
  const [p, setP] = useState<Prefs>(EMPTY_PREFS);
  const [err, setErr] = useState<unknown>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => {
    setErr(null); setSaved(null);
    Promise.all([getPrefOptions(), getPrefs(cand)]).then(([o, s]) => { setOpts(o); setSaved(s); setP(s); }).catch(setErr);
  };
  useEffect(() => { if (cand) load(); }, [cand]);   // eslint-disable-line react-hooks/exhaustive-deps
  const set = (u: Partial<Prefs>) => { setP((x) => ({ ...x, ...u })); setNote(null); };
  const dirty = !!saved && !samePrefs(p, saved);

  async function save() {
    setBusy(true); setErr(null);
    try { const s = await savePrefs(cand, p); setSaved(s); setP(s); setNote("Saved. They appear on Discover as “From your profile” chips, already confirmed. You can unconfirm or remove any of them there."); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  }

  const inPerson = p.workplace.some((w) => w === "hybrid" || w === "onsite");
  return (
    <section className="card space-y-6" aria-label="Your search">
      <div>
        <h2 className="text-2xl">Your search</h2>
        <p className="muted text-sm">Everything here is optional. Leave a group empty for “no preference”. These are saved apart from your resume evidence and don't change your profile.</p>
      </div>
      {err !== null && <ErrorBox error={err} onRetry={load} />}
      {!opts && err === null && <Loading label="Loading your preferences…" />}
      {opts && saved && (
        <>
          <div className="space-y-4">
            <h3 className="text-xl">What you're looking for</h3>
            <Pick label="Role categories" options={opts.categories.map((c) => ({ id: c.id, label: c.label }))} value={p.role_categories} onChange={(v) => set({ role_categories: v })} />
            <Tags label="Roles" value={p.roles} onChange={(v) => set({ roles: v })} placeholder="Add your own role, e.g. data analyst"
              suggestions={["AI engineer", "ML engineer", "Data scientist", "Backend engineer", "Full-stack engineer", "Frontend engineer"]} />
            <p className="muted text-xs">Categories and roles only help rank roles. They never hide one.</p>
            <Pick label="Job type" options={opts.job_types} value={p.job_types} onChange={(v) => set({ job_types: v })} />
          </div>

          <div className="space-y-4">
            <h3 className="text-xl">Where</h3>
            <Pick label="Workplace" options={opts.workplaces} value={p.workplace} onChange={(v) => set({ workplace: v })} />
            <label className="block space-y-1"><span className="eyebrow">Country</span>
              <input className="block w-56" value={p.country ?? ""} onChange={(e) => set({ country: e.target.value || null })} /></label>
            <Tags label="Cities (for hybrid and on-site roles)" value={p.cities} onChange={(v) => set({ cities: v })} placeholder="Add a city, e.g. Pune" />
            {inPerson && p.cities.length === 0 && <p className="text-sm text-warn">Add at least one city, or this won't turn into a location filter.</p>}
          </div>

          <div className="space-y-3">
            <h3 className="text-xl">Pay</h3>
            <label className="block space-y-1"><span className="eyebrow">Minimum stipend per month (INR)</span>
              <span className="flex flex-wrap items-center gap-3">
                <input type="range" min={0} max={100000} step={1000} aria-label="Minimum stipend per month, slider" value={p.min_stipend_inr_month ?? 0}
                  onChange={(e) => set({ min_stipend_inr_month: Number(e.target.value) || null })} className="min-w-40 flex-1 !p-0" />
                <input type="number" min={0} step={1000} aria-label="Minimum stipend per month, number" className="w-32" value={p.min_stipend_inr_month ?? ""}
                  onChange={(e) => set({ min_stipend_inr_month: e.target.value === "" ? null : Math.max(0, Number(e.target.value)) || null })} />
              </span></label>
            <p className="muted text-sm" aria-live="polite">{p.min_stipend_inr_month ? `That is ${yearlyText(p.min_stipend_inr_month)}.` : "No minimum set."} <span className="text-xs">The yearly number is only there to help you read it; roles are filtered on the monthly amount.</span></p>
            <label className="flex items-center gap-2"><input type="checkbox" checked={p.paid_only} onChange={(e) => set({ paid_only: e.target.checked })} />Paid roles only</label>
            <p className="muted text-xs">On Discover this becomes a “From your profile” filter that rules out roles paying less than this per month. Roles paid in another currency or period go to “Needs a check”. MatchLab never converts.</p>
          </div>

          <div className="space-y-4">
            <h3 className="text-xl">Companies</h3>
            {opts.company_attributes_available ? (
              <>
                <Pick label="Size" options={opts.company.size} value={p.company_size} onChange={(v) => set({ company_size: v })} />
                <Pick label="Funding stage" options={opts.company.funding} value={p.company_funding} onChange={(v) => set({ company_funding: v })} />
                <Pick label="Business model" options={opts.company.business_model} value={p.company_business_model} onChange={(v) => set({ company_business_model: v })} />
                <Pick label="Customers" options={opts.company.customers} value={p.company_customers} onChange={(v) => set({ company_customers: v })} />
                <p className="muted text-xs">Companies we have no details for go to “Needs a check”. They are never ruled out by these filters.</p>
              </>
            ) : <p className="muted text-sm">Company filters are off: no company details file was found, so there is nothing to check companies against.</p>}
          </div>

          <div className="space-y-2">
            <h3 className="text-xl">Other</h3>
            <label className="flex items-center gap-2"><input type="checkbox" checked={p.hide_unconfirmed_open} onChange={(e) => set({ hide_unconfirmed_open: e.target.checked })} />Hide roles I could not confirm are open</label>
          </div>

          {note && <Notice>{note}</Notice>}
          <div className="flex flex-wrap items-center gap-3">
            <Btn disabled={busy || !dirty} onClick={save}>{busy ? "Saving…" : "Save preferences"}</Btn>
            <Btn quiet arrow={false} disabled={busy || !dirty} onClick={() => { setP(saved); setNote(null); }}>Discard</Btn>
            <Btn quiet arrow={false} disabled={busy} onClick={() => set({ ...EMPTY_PREFS })}>Clear all</Btn>
            {!dirty && <span className="muted text-sm">No unsaved changes.</span>}
          </div>
        </>
      )}
    </section>
  );
}
