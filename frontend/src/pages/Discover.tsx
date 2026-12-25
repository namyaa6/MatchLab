import { useEffect, useRef, useState } from "react";
import { getCandidates, getProfile, parseIntent, search } from "../api/client";
import { retryOnStale, noteRevision, forgetRevision, jobIdForMatch, matchIdForJob } from "../lib/revision";
import { ResponseGuard } from "../api/guard";
import IntentChips from "../components/IntentChips";
import JobCard from "../components/JobCard";
import JobDetail from "../components/JobDetail";
import ResumeBuilder from "./ResumeBuilder";
import { Btn, Empty, ErrorBox, Heading, Loading, Notice, Section } from "../components/ui";
import { chipLabel, confirmAll, countSuggested, intentNotes } from "../lib/chips";
import { appliedChips, chipSig, syncProfileChips } from "../lib/syncChips";
import { profileOptions } from "../lib/profileNames";
import { countsLine } from "../lib/results";
import { SCORE_HELP } from "../lib/fit";
import { scrollToEl } from "../lib/scroll";
import { reasonLines, reasonText } from "../lib/reasons";
import type { Candidate, Constraint, SearchResponse } from "../types/api";

const JUMPS = [["group-matches", "Matches"], ["group-check", "Needs a check"], ["group-ruled", "Ruled out"]] as const;
const ORDERINGS = [["final", "Best fit first"], ["rrf", "Search relevance"], ["bm25", "Keyword match"]] as const;

export default function Discover({ cand, setCand, refreshKey, onEditPrefs, active = true }: { cand: string; setCand: (id: string) => void; refreshKey: number; onEditPrefs: () => void; active?: boolean }) {
  const [cands, setCands] = useState<Candidate[]>([]);
  const [query, setQuery] = useState("paid AI internship remote India");
  const [ordering, setOrdering] = useState("final");
  const [notes, setNotes] = useState<string[]>([]);
  const [hard, setHard] = useState<Constraint[] | null>(null);       // null = not read yet
  const [soft, setSoft] = useState<Constraint[]>([]);
  const [data, setData] = useState<SearchResponse | null>(null);
  const [dirty, setDirty] = useState(false);
  const [page, setPage] = useState(1);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);               // results are being redone for a changed profile
  const [refreshNote, setRefreshNote] = useState<string | null>(null);
  const openJob = useRef<string | null>(null);                          // the job whose detail is open (its match id changes with the profile revision)
  const [open, setOpen] = useState<string | null>(null);
  const [building, setBuilding] = useState<{ jobId: string; title: string; candId: string } | null>(null);
  const guard = useRef(new ResponseGuard());
  const dismissed = useRef<string[]>([]);       // profile chips the user removed (until the saved value changes)
  const understoodRef = useRef<HTMLHeadingElement>(null);
  const resultsRef = useRef<HTMLHeadingElement>(null);
  const [scrollTo, setScrollTo] = useState<{ what: "understood" | "results"; n: number } | null>(null);
  useEffect(() => {          // runs after the new section has rendered
    if (!scrollTo) return;
    if (scrollTo.what === "understood") scrollToEl(understoodRef.current, { focus: false });
    else scrollToEl(resultsRef.current, { focus: true });
  }, [scrollTo]);

  useEffect(() => { getCandidates().then((c) => { setCands(c); if (c[0] && !cand) setCand(c[0].id); }).catch(setErr); }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  const loadProfile = () => getProfile(cand).then((p) => { guard.current.seeRevision(p.revision); noteRevision(cand, p.revision); return p; });
  useEffect(() => {          // switching profile: fresh guard, no results from the previous one
    if (!cand) return;
    guard.current = new ResponseGuard(); dismissed.current = []; forgetRevision(cand);
    setData(null); setOpen(null); setErr(null); setRefreshNote(null);
    loadProfile().catch(setErr);
  }, [cand]);                // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {          // the profile changed on another screen: refresh the profile revision and the results
    if (refreshKey === 0 || !cand) return;
    // The profile changed. Show nothing from the old revision: redo the search with the NEW revision (read when sent, not from this render),
    // and reopen the job that was open, under its new match id.
    if (!data || !hard) { loadProfile().catch(setErr); return; }
    setRefreshing(true); setRefreshNote(null);
    loadProfile().then(() => run(1, false, "sync", true)).catch(setErr).finally(() => setRefreshing(false));
  }, [refreshKey]);          // eslint-disable-line react-hooks/exhaustive-deps

  async function read() {
    setReading(true); setErr(null); setData(null); setOpen(null);
    try {
      const i = await parseIntent(query, cand || undefined);
      setNotes(intentNotes(i));
      // text chips start as Suggested; profile chips keep the state they have on screen (new ones arrive Confirmed)
      const text = (cs: Constraint[]) => cs.filter((c) => c.source !== "profile").map((c) => ({ ...c, confirmed_by_user: false }));
      const keepProfile = (cs: Constraint[]) => cs.filter((c) => c.source === "profile");
      setHard(syncProfileChips([...text(i.hard_constraints), ...keepProfile(hard ?? [])], i.hard_constraints, dismissed.current).chips);
      setSoft(syncProfileChips([...i.soft_preferences.filter((c) => c.source !== "profile"), ...keepProfile(soft)], i.soft_preferences, dismissed.current).chips);
      setDirty(false);
      setScrollTo({ what: "understood", n: Date.now() });
    } catch (e) { setErr(e); } finally { setReading(false); }
  }

  /** Re-read the saved preferences and bring the profile chips up to date. Other chips and unchanged profile chips keep their state. */
  async function syncChips(h: Constraint[], sf: Constraint[]) {
    const i = await parseIntent(query, cand || undefined);
    const H = syncProfileChips(h, i.hard_constraints, dismissed.current);
    const S = syncProfileChips(sf, i.soft_preferences, dismissed.current);
    return { hard: H.chips, soft: S.chips, changed: H.changed || S.changed };
  }

  /** mode "sync" (default): fetch the latest preferences first. "as-is": use the chips on screen (paging). */
  async function run(p = 1, jump = false, mode: "sync" | "as-is" = "sync", reopen = false) {
    if (!hard) return;
    const id = guard.current.begin();
    setBusy(true); setErr(null);
    try {
      let h = hard, sf = soft;
      if (mode === "sync") { const r = await syncChips(hard, soft); h = r.hard; sf = r.soft; setHard(h); setSoft(sf); }
      const chips = { hard_constraints: h, soft_preferences: sf };
      const r = await retryOnStale(cand, (rev) => search(cand, query, p, ordering, id, rev, chips));   // a 409 is retried once with the revision the server names
      guard.current.seeRevision(r.candidate_revision);
      if (!guard.current.accept(r)) return;                   // outdated response: never shown
      noteRevision(cand, r.candidate_revision);
      setData(r); setPage(p); setDirty(false);
      if (reopen && openJob.current) {                        // the detail on screen belongs to the old revision: swap it for the new one
        const mid = matchIdForJob(r, openJob.current);
        if (mid) setOpen(mid);
        else { setOpen(null); setRefreshNote("Your profile changed and that role is no longer in your results, so we brought you back to the list."); }
      }
      if (jump) setScrollTo({ what: "results", n: Date.now() });
    } catch (e) { setErr(e); if (reopen) setOpen(null); loadProfile().catch(() => undefined); }   // never leave an old-revision detail on screen after a failure
    finally { setBusy(false); }
  }

  useEffect(() => {          // coming back to this tab: pick up preferences saved on the Profile page meanwhile
    if (!active || !hard || !cand) return;
    syncChips(hard, soft).then((r) => {
      if (!r.changed) return;
      setHard(r.hard); setSoft(r.soft);
      if (data) setDirty(true);
    }).catch(setErr);
  }, [active]);              // eslint-disable-line react-hooks/exhaustive-deps

  /** Removing a profile chip is remembered, so it doesn't come back at the next Update results. */
  function setHardChips(next: Constraint[]) {
    (hard ?? []).filter((c) => c.source === "profile" && !next.some((n) => n.key === c.key)).forEach((c) => dismissed.current.push(chipSig(c)));
    setHard(next); if (data) setDirty(true);
  }

  const suggested = hard ? countSuggested(hard) : 0;
  if (building) return <ResumeBuilder cand={building.candId} jobId={building.jobId} jobTitle={building.title} onBack={() => setBuilding(null)} />;
  const openMatch = (id: string | null) => { setOpen(id); openJob.current = id ? jobIdForMatch(data, id) : null; };
  if (open && refreshing) return <Loading label="Updating for your changed profile…" />;
  if (open) return <JobDetail matchId={open} onBack={() => openMatch(null)} onBuild={(jobId, title, candId) => setBuilding({ jobId, title, candId })} />;

  return (
    <div className="space-y-8">
      <div className="space-y-3">
        <Heading before="Find internships that actually" em="fit" />
        <p className="muted max-w-2xl">Describe the role in your own words. We read it, you check what we understood, and only what you confirm is used to rule roles out.</p>
      </div>

      <form className="card flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); read(); }}>
        <label className="min-w-0 flex-[3_1_18rem] space-y-1"><span className="eyebrow">What are you looking for?</span>
          <input className="w-full" value={query} onChange={(e) => { setQuery(e.target.value); setHard(null); setData(null); }} placeholder="e.g. paid AI internship, remote in India" /></label>
        <label className="flex-[1_1_13rem] space-y-1"><span className="eyebrow">Profile</span>
          <select className="w-full" value={cand} onChange={(e) => setCand(e.target.value)}>{profileOptions(cands).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}</select></label>
        <label className="flex-[1_1_13rem] space-y-1"><span className="eyebrow">Order</span>
          <select className="w-full" value={ordering} onChange={(e) => { setOrdering(e.target.value); if (data) setDirty(true); }}>{ORDERINGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <Btn disabled={reading || !cand || !query.trim()}>{reading ? "Reading…" : "Read my search"}</Btn>
      </form>

      {err !== null && <ErrorBox error={err} onRetry={hard ? () => run(page) : read} />}
      {refreshNote && <Notice>{refreshNote}</Notice>}
      {reading && <Loading label="Reading your search…" />}

      {hard && (
        <Section title="What we understood" id="understood" headingRef={understoodRef} hint="These are suggestions. Edit or remove any of them, and confirm the ones you want to act as filters.">
          {notes.map((n) => <Notice key={n}>{n}</Notice>)}
          <IntentChips hard={hard} soft={soft} disabled={busy}
            onHard={setHardChips} onSoft={(s) => { soft.filter((c) => c.source === "profile" && !s.some((n) => n.key === c.key)).forEach((c) => dismissed.current.push(chipSig(c))); setSoft(s); if (data) setDirty(true); }} />
          <div className="flex flex-wrap items-center gap-3">
            {suggested > 0 && <Btn quiet small arrow={false} onClick={() => { setHard(confirmAll(hard)); if (data) setDirty(true); }}>Confirm all ({suggested})</Btn>}
            <Btn disabled={busy || !cand} onClick={() => run(1, true)}>{busy ? "Searching…" : data ? "Update results" : "Find roles"}</Btn>
          </div>
          {suggested > 0 && <p className="muted text-sm">{suggested} suggestion{suggested === 1 ? " isn't" : "s aren't"} applied yet. Until you confirm {suggested === 1 ? "it" : "them"}, {suggested === 1 ? "it does" : "they do"} not rule any role out.</p>}
          {dirty && <Notice>Filters changed. Find roles to update.</Notice>}
          <p className="text-sm"><button type="button" className="link-btn" onClick={onEditPrefs}>Edit my preferences</button> <span className="muted">(saved search preferences on your Profile page)</span></p>
        </Section>
      )}

      {busy && !data && <Loading label="Looking through the roles…" />}

      {data && (
        <>
          <div className="space-y-2">
            <h2 ref={resultsRef} tabIndex={-1} id="results" className="text-3xl">Your results</h2>
            <p className="text-sm" id="applied-filters"><b>Applied filters:</b>{" "}
              {appliedChips(hard ?? []).length ? appliedChips(hard ?? []).map((c) => chipLabel(c)).join(" · ") : <span className="muted">none. Every open role was considered.</span>}</p>
            <p className="band text-sm" aria-live="polite">
              <b>{countsLine(data)}</b>
              <span className="muted"> · {data.total_unique_jobs} roles looked at</span>
              <span className="ml-3 inline-flex flex-wrap gap-x-3">
                {JUMPS.map(([id, label]) => <button key={id} type="button" className="link-btn" onClick={() => scrollToEl(document.getElementById(id)?.querySelector("h2"), { focus: true })}>{label}</button>)}
              </span>
            </p>
          </div>

          <Section title="Matches" id="group-matches" count={data.eligible_count} hint={`Passed everything you confirmed and the basic checks. Best fit first. ${SCORE_HELP}`}>
            {data.results.length === 0 && <Empty title="No matches for these filters">Loosen a filter (remove or unconfirm a chip) and update the results.</Empty>}
            {data.results.map((h) => <JobCard key={h.job.id} hit={h} kind="match" onOpen={openMatch} />)}
            {data.pagination.pages > 1 && (
              <nav className="flex items-center gap-3 text-sm" aria-label="Pages of matches">
                <Btn quiet small arrow={false} disabled={page <= 1 || busy} onClick={() => run(page - 1, false, "as-is")}>Previous</Btn>
                <span>Page {data.pagination.page} of {data.pagination.pages}</span>
                <Btn quiet small arrow={false} disabled={page >= data.pagination.pages || busy} onClick={() => run(page + 1, false, "as-is")}>Next</Btn>
              </nav>)}
          </Section>

          <Section title="Needs a check" id="group-check" count={data.needs_verification_count} hint="These might fit, but the posting doesn't say something you asked for. Each card says what to check.">
            {data.needs_verification.length === 0 && <p className="muted text-sm">Nothing here. Every role either matched or was ruled out.</p>}
            {data.needs_verification.map((h) => <JobCard key={h.job.id} hit={h} kind="check" onOpen={openMatch} />)}
          </Section>

          <Section title="Ruled out" id="group-ruled" count={data.excluded_count} hint="These failed something you confirmed or a basic check, so they are not scored.">
            {data.excluded_count === 0 ? <p className="muted text-sm">Nothing was ruled out.</p> : (
              <div className="card space-y-3">
                <ul className="list-disc space-y-0.5 pl-5 text-sm">{reasonLines(data.excluded_by_reason).map((l) => <li key={l}>{l}</li>)}</ul>
                <details><summary className="cursor-pointer text-sm font-medium">Show the {data.excluded.length} roles and why</summary>
                  <ul className="mt-2 space-y-2 text-sm">{data.excluded.map((x) => (
                    <li key={x.job.id}><b>{x.job.title}</b> <span className="muted">· {x.job.company}</span>
                      <ul className="muted list-disc pl-5 text-xs">{x.reasons.map((c) => <li key={c}>{x.details?.[c] ?? reasonText(c)}</li>)}</ul></li>))}</ul>
                </details>
              </div>)}
          </Section>

          <details className="muted text-xs"><summary className="cursor-pointer">Advanced</summary>
            <p className="mt-1">Ranking engine: {data.embedder.name} {data.embedder.is_real ? "(real model)" : "(simple fallback; results will differ from the real model)"}.</p></details>
        </>
      )}
    </div>
  );
}
