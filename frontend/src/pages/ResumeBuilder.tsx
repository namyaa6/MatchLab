import { useEffect, useState } from "react";
import { buildDraft, DraftRefusedError, exportDraft, getDraft, getResumeStyle, restoreDraft, saveDraft } from "../api/client";
import CompareOriginal from "../components/CompareOriginal";
import ResumeEditor from "../components/ResumeEditor";
import { Badge, Btn, ErrorBox, Heading, Loading, Notice } from "../components/ui";
import { canRestore, estimatePages, isDirty, pageWarning, REBUILT_NOTICE, resetAll, showRebuiltNotice } from "../lib/resumeDraft";
import type { DraftRefusal, ResumeDraft, ResumeStyle } from "../types/api";

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function ResumeBuilder({ cand, jobId, jobTitle, onBack }: { cand: string; jobId: string; jobTitle: string; onBack: () => void }) {
  const [draft, setDraft] = useState<ResumeDraft | null>(null);
  const [base, setBase] = useState<ResumeDraft | null>(null);
  const [saved, setSaved] = useState<ResumeDraft | null>(null);       // what is stored; null = never saved
  const [savedAt, setSavedAt] = useState<string | null>(null);
  const [outdated, setOutdated] = useState(false);
  const [rebuilt, setRebuilt] = useState(false);                      // the saved draft was stale; this is a fresh, unsaved build
  const [backupAt, setBackupAt] = useState<string | null>(null);      // an earlier saved version can be restored
  const [refusals, setRefusals] = useState<DraftRefusal[]>([]);
  const [err, setErr] = useState<unknown>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [look, setLook] = useState<ResumeStyle | null>(null);       // colours / headings / bullets, shared with the exports
  useEffect(() => { getResumeStyle(cand).then((v) => setLook(v.style)).catch(() => setLook(null)); }, [cand]);   // no style = the plain preview

  const build = async () => {
    const v = await buildDraft(cand, jobId);
    setDraft(v.draft); setBase(v.base); setSaved(null); setSavedAt(null); setOutdated(false); setRefusals([]); setBackupAt(v.backup_saved_at ?? null); setRebuilt(false);
  };
  const load = async () => {
    setErr(null); setDraft(null);
    try {
      const v = await getDraft(cand, jobId);
      if (v) {
        setDraft(v.draft); setBase(v.base); setOutdated(v.outdated); setBackupAt(v.backup_saved_at ?? null); setRebuilt(!!v.rebuilt);
        if (v.rebuilt) { setSaved(null); setSavedAt(null); }          // rebuilt automatically: not saved until you click Save draft
        else { setSaved(v.draft); setSavedAt(v.saved_at); }
      }
      else await build();
    } catch (e) { setErr(e); }
  };
  useEffect(() => { load(); }, [cand, jobId]);   // eslint-disable-line react-hooks/exhaustive-deps

  const dirty = !!draft && isDirty(draft, saved);
  const pages = draft ? estimatePages(draft) : 1;
  const warn = pageWarning(pages);

  async function run(f: () => Promise<void>) {
    setBusy(true); setErr(null); setNote(null);
    try { await f(); }
    catch (e) {
      if (e instanceof DraftRefusedError) { setRefusals(e.refusals); setNote(null); setErr(new Error(`${e.refusals.length} edit${e.refusals.length === 1 ? " isn't" : "s aren't"} supported by your resume. They are marked in red below; change or remove them and save again.`)); }
      else setErr(e);
    } finally { setBusy(false); }
  }

  const save = () => run(async () => {
    const v = await saveDraft(cand, jobId, draft!, base!);
    setSaved(v.draft); setSavedAt(v.saved_at); setOutdated(v.outdated); setRefusals([]); setRebuilt(false); setBackupAt(v.backup_saved_at ?? null);
    setNote("Draft saved. Your profile and your original resume file were not changed.");
  });
  const doExport = (fmt: "pdf" | "docx") => run(async () => {
    const r = await exportDraft(cand, jobId, fmt);
    download(r.blob, r.name);
    setNote(`${fmt === "pdf" ? "PDF" : "Word file"} downloaded${r.pages ? ` (${r.pages} page${r.pages === 1 ? "" : "s"})` : ""}. A copy is also saved in data/private/exports/ as “${r.name}”.`);
  });
  const startAgain = () => {
    if (dirty && !window.confirm("Start again from your profile? Your unsaved changes will be lost.")) return;
    run(build);
  };
  const restore = () => {
    if (dirty && !window.confirm("Restore your earlier version? Your unsaved changes will be lost.")) return;
    run(async () => {
      const v = await restoreDraft(cand, jobId);
      setDraft(v.draft); setBase(v.base); setSaved(null); setSavedAt(null); setOutdated(false); setRefusals([]); setRebuilt(false);
      setNote("Your earlier version is back. It is not saved yet. It is checked against your profile when you save.");
    });
  };
  const back = () => { if (dirty && !window.confirm("You have unsaved changes. Leave anyway?")) return; onBack(); };

  return (
    <div className="space-y-6">
      <Btn quiet small arrow={false} onClick={back}>← Back to the job</Btn>
      <div className="space-y-2">
        <Heading before="Your resume, tailored to" em={jobTitle || "this role"} />
        <p className="muted max-w-2xl">Same sections as your own resume, with the most relevant projects, bullets and skills first. Click any text to change it. Skills are only named where your resume already shows them, and nothing is invented.</p>
      </div>

      {err !== null && <ErrorBox error={err} />}
      {note && <Notice>{note}</Notice>}
      {showRebuiltNotice(rebuilt, saved) && <Notice>{REBUILT_NOTICE}</Notice>}
      {outdated && !rebuilt && <Notice>Your profile changed after this draft was saved. Use “Start again” to rebuild it from the latest profile.</Notice>}
      {!draft && err === null && <Loading label="Building your tailored resume…" />}

      {draft && base && (
        <>
          <div className="band flex flex-wrap items-center gap-3">
            <Badge tone={dirty ? "warn" : "ok"}>{!saved ? "Not saved yet" : dirty ? "Unsaved changes" : "Saved"}</Badge>
            {savedAt && !dirty && <span className="muted text-xs">{savedAt.replace("T", " ").slice(0, 16)} UTC</span>}
            <span role="status" className={`text-sm ${warn.level === "hard" ? "font-medium text-bad" : warn.level === "soft" ? "text-warn" : "muted"}`}>{warn.text}</span>
            <span className="ml-auto flex flex-wrap gap-2">
              <Btn small disabled={busy || !dirty} onClick={save}>{busy ? "Working…" : "Save draft"}</Btn>
              <Btn small quiet arrow={false} disabled={busy || dirty || !saved} onClick={() => doExport("pdf")}>Export PDF</Btn>
              <Btn small quiet arrow={false} disabled={busy || dirty || !saved} onClick={() => doExport("docx")}>Export Word</Btn>
              <Btn small quiet arrow={false} disabled={busy} onClick={() => setDraft(resetAll(draft, base))}>Reset whole draft</Btn>
              <Btn small quiet arrow={false} disabled={busy} onClick={startAgain}>Start again from profile</Btn>
              {canRestore(backupAt) && <Btn small quiet arrow={false} disabled={busy} onClick={restore}>Restore earlier version</Btn>}
            </span>
          </div>
          {(dirty || !saved) && <p className="muted text-xs">Save the draft before exporting, so the file matches what you see.</p>}
          <p className="muted text-xs">Your name, email, phone and links are typed here and kept only in the local database on this computer. They are never sent anywhere else.</p>
          <CompareOriginal cand={cand} jobId={jobId} draft={draft} />
          <ResumeEditor draft={draft} base={base} refusals={refusals} disabled={busy} style={look}
            onChange={(d) => { setDraft(d); if (refusals.length) setRefusals([]); setNote(null); }} />
        </>
      )}
    </div>
  );
}
