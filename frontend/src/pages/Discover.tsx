import { useEffect, useState } from "react";
import { getCandidates, search } from "../api/client";
import type { Candidate, Constraint, SearchResponse } from "../types/api";
import JobCard from "../components/JobCard";

const ORDERINGS = [["final", "Hybrid + evidence"], ["rrf", "Hybrid (RRF)"], ["bm25", "BM25 only"]] as const;

const chip = (c: Constraint) => `${c.key}: ${typeof c.value === "object" ? JSON.stringify(c.value) : String(c.value)}`;

export default function Discover() {
  const [cands, setCands] = useState<Candidate[]>([]);
  const [cand, setCand] = useState("");
  const [query, setQuery] = useState("paid AI internship remote India");
  const [ordering, setOrdering] = useState("final");
  const [data, setData] = useState<SearchResponse | null>(null);
  const [page, setPage] = useState(1);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getCandidates().then((c) => { setCands(c); if (c[0]) setCand(c[0].id); }).catch((e) => setErr(String(e)));
  }, []);

  async function run(p = 1) {
    setBusy(true); setErr(null);
    try { setData(await search(cand, query, p, ordering)); setPage(p); }
    catch (e) { setErr(String(e)); }
    finally { setBusy(false); }
  }

  return (
    <main className="mx-auto max-w-4xl space-y-4 p-6">
      <h1 className="text-2xl font-bold">MatchLab · Discover</h1>
      <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); run(1); }}>
        <input className="min-w-64 flex-1 rounded border border-slate-300 px-3 py-2" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Describe the role you want" />
        <select className="rounded border border-slate-300 px-2" value={cand} onChange={(e) => setCand(e.target.value)}>
          {cands.map((c) => <option key={c.id} value={c.id}>{c.id} ({c.fixture_type}, grad {c.grad_year ?? "not stated"})</option>)}
        </select>
        <select className="rounded border border-slate-300 px-2" value={ordering} onChange={(e) => setOrdering(e.target.value)}>
          {ORDERINGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <button className="rounded bg-indigo-600 px-4 py-2 text-white disabled:opacity-50" disabled={busy || !cand || !query.trim()}>{busy ? "Searching…" : "Search"}</button>
      </form>
      {err && <p className="rounded bg-red-50 p-3 text-sm text-red-700">{err}</p>}

      {data && (
        <>
          <section className="space-y-2 rounded border border-slate-200 bg-slate-50 p-3 text-sm">
            <div className="flex flex-wrap gap-2">
              {data.intent.hard_constraints.map((c, i) => <span key={"h" + i} className="rounded bg-slate-800 px-2 py-0.5 text-white">hard · {chip(c)}</span>)}
              {data.intent.soft_preferences.map((c, i) => <span key={"s" + i} className="rounded bg-slate-200 px-2 py-0.5">soft · {chip(c)}</span>)}
            </div>
            <p>
              <b>{data.eligible_count}</b> eligible · <b>{data.needs_verification_count}</b> need verification · <b>{data.excluded_count}</b> excluded
              <span className="text-slate-500"> (of {data.total_unique_jobs} unique jobs)</span>
            </p>
            {data.excluded_count > 0 && (
              <p className="text-xs text-slate-500">Excluded: {Object.entries(data.excluded_by_reason).map(([k, v]) => `${k} ×${v}`).join(", ")}</p>
            )}
            <p className="text-xs text-slate-500">
              Embedder: {data.embedder.name} {data.embedder.is_real ? "(real)" : `(FALLBACK — ${data.embedder.fallback_reason ?? "not the real model"})`} · ordering: {data.ordering}
            </p>
          </section>

          <section className="space-y-3">
            {data.results.map((h) => <JobCard key={h.job.id} hit={h} />)}
            {data.results.length === 0 && <p className="text-slate-500">No eligible jobs for this query.</p>}
            <div className="flex items-center gap-3 text-sm">
              <button className="rounded border px-3 py-1 disabled:opacity-40" disabled={page <= 1 || busy} onClick={() => run(page - 1)}>Prev</button>
              <span>Page {data.pagination.page} of {Math.max(1, data.pagination.pages)}</span>
              <button className="rounded border px-3 py-1 disabled:opacity-40" disabled={page >= data.pagination.pages || busy} onClick={() => run(page + 1)}>Next</button>
            </div>
          </section>

          {data.needs_verification.length > 0 && (
            <section className="space-y-3">
              <h2 className="text-lg font-semibold">Needs verification ({data.needs_verification.length})</h2>
              <p className="text-sm text-slate-500">Not ranked with the feed: a stated requirement could not be checked from the posting.</p>
              {data.needs_verification.map((h) => <JobCard key={h.job.id} hit={h} />)}
            </section>
          )}
        </>
      )}
    </main>
  );
}
