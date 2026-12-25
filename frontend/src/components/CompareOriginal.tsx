import { useEffect, useState } from "react";
import { compareDraft } from "../api/client";
import { changeLines } from "../lib/compare";
import type { CompareView, ResumeDraft } from "../types/api";

/** Original vs tailored: a closed-by-default panel listing, per section, what differs from the profile's own content. Read-only. */
export default function CompareOriginal({ cand, jobId, draft }: { cand: string; jobId: string; draft: ResumeDraft }) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<CompareView | null>(null);
  const [err, setErr] = useState(false);
  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => { compareDraft(cand, jobId, draft).then((v) => { setView(v); setErr(false); }).catch(() => setErr(true)); }, 300);   // follows your edits
    return () => clearTimeout(t);
  }, [open, draft, cand, jobId]);
  return (
    <details className="card" onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}>
      <summary className="cursor-pointer font-medium">Original vs tailored</summary>
      <div className="mt-3 space-y-3 text-sm">
        {err && <p className="text-bad">Couldn't compare just now.</p>}
        {!view && !err && <p className="muted">Comparing…</p>}
        {view && (
          <>
            <p className="muted text-xs">{view.note}</p>
            {view.sections.map((s) => (
              <div key={s.id}>
                <h4 className="eyebrow mb-1">{s.title}</h4>
                <ul className="list-disc space-y-0.5 pl-5">{changeLines(s.lines).map((l, i) => <li key={i} className={l === "No changes." ? "muted" : ""}>{l}</li>)}</ul>
              </div>
            ))}
          </>
        )}
      </div>
    </details>
  );
}
