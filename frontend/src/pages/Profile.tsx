import { noteRevision } from "../lib/revision";
import { useEffect, useRef, useState } from "react";
import { checkResume, getProfile, resumeOriginalUrl, saveProfile, uploadResume, StaleRevisionError } from "../api/client";
import CandidatePicker from "../components/CandidatePicker";
import type { PatchBody } from "../components/draft";
import PreferencesPanel from "../components/PreferencesPanel";
import ProfilePanel from "../components/ProfilePanel";
import { Btn, ErrorBox, Heading, Loading, Notice } from "../components/ui";
import type { Profile as ProfileT, ResumeCheck, UploadResult } from "../types/api";

export default function Profile({ cand, setCand, onChanged }: { cand: string; setCand: (id: string) => void; onChanged: () => void }) {
  const [profile, setProfile] = useState<ProfileT | null>(null);
  const [check, setCheck] = useState<ResumeCheck | null>(null);
  const [upload, setUpload] = useState<UploadResult | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pickKey, setPickKey] = useState(0);
  const file = useRef<HTMLInputElement>(null);

  const load = async () => {
    const p = await getProfile(cand);
    noteRevision(cand, p.revision);
    setProfile(p);
    setCheck(p.resume_id ? await checkResume(p.resume_id) : null);
  };
  useEffect(() => { if (!cand) return; setProfile(null); setErr(null); setNote(null); load().catch(setErr); }, [cand]);   // eslint-disable-line react-hooks/exhaustive-deps

  async function onFile(f: File | undefined) {
    if (!f) return;
    setBusy(true); setErr(null); setNote(null);
    try {
      const r = await uploadResume(f);
      setUpload(r); setPickKey((k) => k + 1); setCand(r.candidate_id); onChanged();
      setNote("Resume read. Review the skills we found below: none are accepted until you accept them.");
    } catch (e) { setErr(e); } finally { setBusy(false); if (file.current) file.current.value = ""; }
  }

  async function apply(p: PatchBody) {
    if (!profile) return;
    setBusy(true); setErr(null); setNote(null);
    try {
      const saved = await saveProfile(cand, { ...p, expected_revision: profile.revision });
      noteRevision(cand, saved.profile.revision);          // the shared revision is updated from the response itself
      await load(); onChanged();
      setNote("Saved. Your results will update the next time you look at them.");
    } catch (e) {
      if (e instanceof StaleRevisionError) { noteRevision(cand, e.currentRevision); setNote("Your profile changed somewhere else, so we reloaded it. Please make your changes again."); await load().catch(setErr); }
      else setErr(e);
    } finally { setBusy(false); }
  }

  return (
    <div className="space-y-8">
      <div className="space-y-3">
        <Heading before="Your" em="profile" after="and what backs it" />
        <p className="muted max-w-2xl">Skills only count when there is evidence for them. Accept the ones you can back up; we never guess the rest.</p>
      </div>

      <div className="card flex flex-wrap items-end gap-4">
        <CandidatePicker value={cand} onChange={setCand} refreshKey={pickKey} />
        <div className="space-y-1">
          <label htmlFor="resume-file" className="eyebrow block">Upload a resume (PDF)</label>
          <input id="resume-file" ref={file} type="file" accept="application/pdf,.pdf" disabled={busy} onChange={(e) => onFile(e.target.files?.[0])} />
        </div>
      </div>

      {err !== null && <ErrorBox error={err} onRetry={() => load().catch(setErr)} />}
      {note && <Notice>{note}</Notice>}
      {busy && <Loading label="Working…" />}
      {upload && (upload.unparsed.length > 0 || upload.dropped_contact_lines > 0) && (
        <div className="card text-sm space-y-1">
          <p className="font-medium">What we could not use</p>
          {upload.dropped_contact_lines > 0 && <p className="muted">{upload.dropped_contact_lines} contact line(s) were left out on purpose and are not stored.</p>}
          {upload.unparsed.length > 0 && <ul className="muted list-disc pl-5">{upload.unparsed.map((u) => <li key={u}>{u}</li>)}</ul>}
        </div>
      )}

      {!profile && err === null && <Loading label="Loading your profile…" />}
      {profile && (
        <>
          <section className="card space-y-2" aria-label="Original resume">
            <h2 className="text-2xl">Original resume</h2>
            {profile.resume_id && check?.found ? (
              <>
                <p><a href={resumeOriginalUrl(profile.resume_id)} target="_blank" rel="noreferrer">Open the original PDF</a> <span className="muted text-sm">(kept exactly as uploaded)</span></p>
                <p className="text-sm">Fingerprint (SHA-256): <code className="break-all">{check.recorded_sha256}</code></p>
                <p className="text-sm">{check.unchanged ? "The stored file still matches its fingerprint." : "The stored file no longer matches its fingerprint. It may have been changed."}</p>
              </>
            ) : <p className="muted text-sm">This is a sample profile with no uploaded PDF, so there is no original file to show.</p>}
          </section>
          <PreferencesPanel cand={cand} />
          <ProfilePanel key={`${profile.id}-${profile.revision}`} profile={profile} busy={busy} onApply={apply} />
        </>
      )}
    </div>
  );
}
