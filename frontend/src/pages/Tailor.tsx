import { useEffect, useState } from "react";
import { decide, getJobs, getProfile, listPatches, manualPatch, RefusedError, StaleRevisionError, tailor } from "../api/client";
import CandidatePicker from "../components/CandidatePicker";
import DiffView from "../components/DiffView";
import { Btn, ErrorBox, Heading, Loading, Notice } from "../components/ui";
import { displayList } from "../lib/display";
import type { Job, Patch, Profile } from "../types/api";

const KIND: Record<string, string> = {
  add_skill: "Name a skill this project already shows", alias_term: "Use the job's wording", reorder: "Reorder bullets",
  llm_rewrite: "Reworded (language model, validated)", manual: "Your own edit",
};

export default function Tailor({ cand, setCand, onChanged }: { cand: string; setCand: (id: string) => void; onChanged: () => void }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [job, setJob] = useState("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [patches, setPatches] = useState<Patch[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [bullet, setBullet] = useState("");
  const [text, setText] = useState("");

  useEffect(() => {
    getJobs().then((js) => { const open = js.filter((j) => !["verified_closed", "expired"].includes(j.verification_status)); setJobs(open); if (open[0]) setJob((j) => j || open[0].id); }).catch((e) => setErr(e));
  }, []);
  useEffect(() => { if (cand) { setPatches([]); setNote(null); getProfile(cand).then(setProfile).catch((e) => setErr(e)); } }, [cand]);

  const bullets = profile ? [...profile.projects, ...profile.experience].flatMap((e) => e.bullets.map((b) => ({ ...b, entry: e.title }))) : [];
  const reload = async () => { setProfile(await getProfile(cand)); if (job) setPatches(await listPatches(cand, job)); };

  async function suggest() {
    setBusy(true); setErr(null); setNote(null);
    try { const r = await tailor(cand, job); setPatches(r.patches); if (r.patches.length === 0) setNote("No evidence-backed edits for this job: nothing in your profile can be added or reworded without inventing something."); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  }

  async function act(p: Patch, decision: "accept" | "reject") {
    setBusy(true); setErr(null);
    try {
      await decide(p.id, decision, profile?.revision);
      if (decision === "accept") onChanged();
      setNote(decision === "accept" ? "Accepted. Your profile now has this wording; the original resume file is unchanged." : "Rejected. Nothing changed.");
      await reload();
    } catch (e) {
      if (e instanceof StaleRevisionError) { setNote("Your profile changed since you loaded it. Reloaded."); await reload(); }
      else if (e instanceof RefusedError) { setErr(new Error(e.message)); await reload(); }
      else setErr(e);
    } finally { setBusy(false); }
  }

  async function tryManual() {
    setBusy(true); setErr(null); setNote(null);
    try { await manualPatch(cand, bullet, text, job); setNote("Your edit passed the evidence checks and was added below for review."); await reload(); }
    catch (e) { setErr(e instanceof RefusedError ? new Error(e.message) : e); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-8">
      <div className="space-y-3">
        <Heading before="Reword your resume, only with" em="evidence" />
        <p className="muted max-w-2xl">Nothing is applied until you accept it. Accepting updates your profile as a new saved version; the uploaded resume file is never edited. A skill is only named in a bullet if the same project or role already shows it.</p>
      </div>
      <div className="card flex flex-wrap items-end gap-3">
        <CandidatePicker value={cand} onChange={setCand} />
        <label className="min-w-0 flex-1 space-y-1"><span className="eyebrow block">Role</span>
          <select className="w-full" value={job} onChange={(e) => setJob(e.target.value)}>
            {jobs.map((j) => <option key={j.id} value={j.id}>{j.title} · {j.company}</option>)}
          </select></label>
        <Btn disabled={busy || !cand || !job} onClick={suggest}>Suggest edits</Btn>
      </div>
      {err !== null && <ErrorBox error={err} />}
      {busy && <Loading label="Checking your evidence…" />}
      {note && <Notice>{note}</Notice>}

      <ul className="space-y-3">
        {patches.map((p) => (
          <li key={p.id} className="card space-y-3">
            <div className="flex items-center justify-between text-sm">
              <span className="font-medium">{KIND[p.kind] ?? p.kind}{p.added_skills.length > 0 && ` · adds ${displayList(p.added_skills)}`}</span>
              <span className="muted">{p.decision !== "undecided" ? p.decision : p.applies_now ? "pending" : "no longer applies to the current profile"}</span>
            </div>
            {p.kind === "reorder"
              ? <p className="text-sm">New order of bullets: {p.proposed_order.join(" → ")} <span className="muted">(was {p.original_order.join(" → ")})</span></p>
              : <DiffView before={p.original_text} after={p.proposed_text} />}
            <p className="muted text-sm">{p.rationale}</p>
            <details className="muted text-xs">
              <summary className="cursor-pointer">Evidence this relies on ({p.evidence.length})</summary>
              <ul className="ml-4 list-disc">{p.evidence.map((e) => <li key={e.id}>[{e.section}{e.parent_id ? ` / ${e.parent_id}` : ""}] {e.text}</li>)}</ul>
            </details>
            <div className="flex gap-2">
              <Btn small disabled={busy || p.decision !== "undecided" || !p.applies_now} onClick={() => act(p, "accept")}>Accept</Btn>
              <Btn quiet small arrow={false} disabled={busy || p.decision !== "undecided"} onClick={() => act(p, "reject")}>Reject</Btn>
            </div>
          </li>
        ))}
      </ul>

      <section className="card space-y-3 text-sm">
        <h2 className="text-2xl">Try your own wording</h2>
        <select className="max-w-full" value={bullet} onChange={(e) => { setBullet(e.target.value); setText(bullets.find((b) => b.id === e.target.value)?.text ?? ""); }}>
          <option value="">choose a bullet…</option>
          {bullets.map((b) => <option key={b.id} value={b.id}>{b.entry} · {b.text.slice(0, 60)}…</option>)}
        </select>
        <textarea aria-label="Your wording" className="h-24 w-full" value={text} onChange={(e) => setText(e.target.value)} />
        <Btn quiet arrow={false} disabled={busy || !bullet || !text.trim()} onClick={tryManual}>Check this edit</Btn>
      </section>
    </div>
  );
}
