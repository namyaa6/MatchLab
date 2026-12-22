import { useEffect, useState } from "react";
import { decide, getJobs, getProfile, listPatches, manualPatch, RefusedError, StaleRevisionError, tailor } from "../api/client";
import CandidatePicker from "../components/CandidatePicker";
import DiffView from "../components/DiffView";
import type { Job, Patch, Profile } from "../types/api";

const KIND: Record<string, string> = {
  add_skill: "Name a skill this project already shows", alias_term: "Use the job's wording", reorder: "Reorder bullets",
  llm_rewrite: "Reworded (language model, validated)", manual: "Your own edit",
};

export default function Tailor({ cand, setCand }: { cand: string; setCand: (id: string) => void }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [job, setJob] = useState("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [patches, setPatches] = useState<Patch[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [bullet, setBullet] = useState("");
  const [text, setText] = useState("");

  useEffect(() => {
    getJobs().then((js) => { const open = js.filter((j) => !["verified_closed", "expired"].includes(j.verification_status)); setJobs(open); if (open[0]) setJob((j) => j || open[0].id); }).catch((e) => setErr(String(e)));
  }, []);
  useEffect(() => { if (cand) { setPatches([]); setNote(null); getProfile(cand).then(setProfile).catch((e) => setErr(String(e))); } }, [cand]);

  const bullets = profile ? [...profile.projects, ...profile.experience].flatMap((e) => e.bullets.map((b) => ({ ...b, entry: e.title }))) : [];
  const reload = async () => { setProfile(await getProfile(cand)); if (job) setPatches(await listPatches(cand, job)); };

  async function suggest() {
    setBusy(true); setErr(null); setNote(null);
    try { const r = await tailor(cand, job); setPatches(r.patches); if (r.patches.length === 0) setNote("No evidence-backed edits for this job: nothing in your profile can be added or reworded without inventing something."); }
    catch (e) { setErr(String(e)); } finally { setBusy(false); }
  }

  async function act(p: Patch, decision: "accept" | "reject") {
    setBusy(true); setErr(null);
    try {
      const r = await decide(p.id, decision, profile?.revision);
      setNote(decision === "accept" ? "Accepted. Your profile now has this wording; the original resume file is unchanged." : "Rejected. Nothing changed.");
      await reload();
    } catch (e) {
      if (e instanceof StaleRevisionError) { setNote("Your profile changed since you loaded it. Reloaded."); await reload(); }
      else if (e instanceof RefusedError) { setErr(`Refused: ${e.message}`); await reload(); }
      else setErr(String(e));
    } finally { setBusy(false); }
  }

  async function tryManual() {
    setBusy(true); setErr(null); setNote(null);
    try { await manualPatch(cand, bullet, text, job); setNote("Your edit passed the evidence checks and was added below for review."); await reload(); }
    catch (e) { setErr(e instanceof RefusedError ? `Refused (${e.reason}): ${e.message}` : String(e)); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold">Tailor resume bullets</h1>
        <CandidatePicker value={cand} onChange={setCand} />
        <select className="max-w-xs rounded border border-slate-300 px-2 py-1" value={job} onChange={(e) => setJob(e.target.value)}>
          {jobs.map((j) => <option key={j.id} value={j.id}>{j.id} · {j.title} · {j.company}</option>)}
        </select>
        <button className="rounded bg-indigo-600 px-3 py-1 text-white disabled:opacity-50" disabled={busy || !cand || !job} onClick={suggest}>Suggest edits</button>
      </div>
      <p className="text-xs text-slate-500">Nothing is applied until you accept it. Accepting updates your profile (as a new saved version); the uploaded resume file is never edited. A skill is only named in a bullet if the same project or role already shows it.</p>
      {err && <p className="rounded bg-red-50 p-3 text-sm text-red-700">{err}</p>}
      {note && <p className="rounded bg-emerald-50 p-3 text-sm text-emerald-800">{note}</p>}

      <ul className="space-y-3">
        {patches.map((p) => (
          <li key={p.id} className="space-y-2 rounded-lg border border-slate-200 bg-white p-3">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span className="font-medium text-slate-700">{KIND[p.kind] ?? p.kind}{p.added_skills.length > 0 && ` · adds ${p.added_skills.join(", ")}`}</span>
              <span>{p.decision !== "undecided" ? p.decision : p.applies_now ? "pending" : "no longer applies to the current profile"}</span>
            </div>
            {p.kind === "reorder"
              ? <p className="text-sm">New order of bullets: {p.proposed_order.join(" → ")} <span className="text-slate-400">(was {p.original_order.join(" → ")})</span></p>
              : <DiffView before={p.original_text} after={p.proposed_text} />}
            <p className="text-xs text-slate-600">{p.rationale}</p>
            <details className="text-xs text-slate-600">
              <summary className="cursor-pointer">Evidence this relies on ({p.evidence.length})</summary>
              <ul className="ml-4 list-disc">{p.evidence.map((e) => <li key={e.id}>[{e.section}{e.parent_id ? ` / ${e.parent_id}` : ""}] {e.text}</li>)}</ul>
            </details>
            <div className="flex gap-2">
              <button className="rounded bg-emerald-600 px-3 py-1 text-sm text-white disabled:opacity-40" disabled={busy || p.decision !== "undecided" || !p.applies_now} onClick={() => act(p, "accept")}>Accept</button>
              <button className="rounded border px-3 py-1 text-sm disabled:opacity-40" disabled={busy || p.decision !== "undecided"} onClick={() => act(p, "reject")}>Reject</button>
            </div>
          </li>
        ))}
      </ul>

      <section className="space-y-2 rounded border border-dashed border-slate-300 p-3 text-sm">
        <h2 className="font-semibold">Try your own wording</h2>
        <select className="max-w-full rounded border px-2 py-1" value={bullet} onChange={(e) => { setBullet(e.target.value); setText(bullets.find((b) => b.id === e.target.value)?.text ?? ""); }}>
          <option value="">choose a bullet…</option>
          {bullets.map((b) => <option key={b.id} value={b.id}>{b.entry} · {b.text.slice(0, 60)}…</option>)}
        </select>
        <textarea className="h-20 w-full rounded border p-2" value={text} onChange={(e) => setText(e.target.value)} />
        <button className="rounded border px-3 py-1 disabled:opacity-40" disabled={busy || !bullet || !text.trim()} onClick={tryManual}>Check this edit</button>
      </section>
    </div>
  );
}
