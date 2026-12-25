import { ApiError } from "../lib/errors";
import type { CompareView, StyleView, DraftRefusal, DraftView, ResumeDraft, Candidate, Constraint, Intent, MatchDetail, ResumeCheck, UploadResult, Gaps, PatchResponse, PrefOptions, Prefs, Profile, ProfilePatch, SearchResponse } from "../types/api";

export const BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

/** Thrown for HTTP 409: the client edited or searched with an outdated profile revision. */
export class StaleRevisionError extends Error {
  constructor(public currentRevision: number, message: string) { super(message); }
}

async function j<T>(r: Response): Promise<T> {
  if (r.status === 409) {
    const d = (await r.json()).detail;
    throw new StaleRevisionError(d.current_revision, d.message);
  }
  if (!r.ok) {
    const body = await r.json().catch(() => null);
    const d = body?.detail;
    throw new ApiError(r.status, typeof d === "string" ? d : d?.message ?? null);
  }
  return r.json() as Promise<T>;
}

const post = (path: string, method: string, body: unknown) =>
  fetch(`${BASE}${path}`, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const getCandidates = () => fetch(`${BASE}/candidates`).then((r) => j<Candidate[]>(r));
export const getProfile = (id: string) => fetch(`${BASE}/profiles/${id}`).then((r) => j<Profile>(r));
export const saveProfile = (id: string, patch: ProfilePatch) => post(`/profiles/${id}`, "PATCH", patch).then((r) => j<PatchResponse>(r));

/** The server's reading of a search sentence. Every constraint comes back UNCONFIRMED ("suggested"). */
export const parseIntent = (query: string, candidate_id?: string) => post("/intent", "POST", { query, candidate_id }).then((r) => j<Intent>(r));

/** Saved search preferences. Stored apart from the profile: saving creates no profile revision. */
export const getSkillDisplay = () => fetch(`${BASE}/skills/display`).then((r) => j<Record<string, string>>(r));
export const getPrefOptions = () => fetch(`${BASE}/preferences/options`).then((r) => j<PrefOptions>(r));
export const getPrefs = (id: string) => fetch(`${BASE}/profiles/${id}/preferences`).then((r) => j<Prefs>(r));
export const savePrefs = (id: string, p: Prefs) => post(`/profiles/${id}/preferences`, "PUT", p).then((r) => j<Prefs>(r));

export interface Chips { hard_constraints: Constraint[]; soft_preferences: Constraint[] }

/** `chips` omitted = the query text is applied as written. With chips, only CONFIRMED hard constraints filter. */
export const search = (candidate_id: string, query: string, page: number, ordering: string, request_id: string,
                       candidate_revision?: number, chips?: Chips) =>
  post("/search", "POST", { candidate_id, query, page, ordering, request_id, candidate_revision, intent: chips }).then((r) => j<SearchResponse>(r));

export const getMatch = (id: string) => fetch(`${BASE}/matches/${id}`).then((r) => j<MatchDetail>(r));
export const resumeOriginalUrl = (rid: string) => `${BASE}/resumes/${rid}/original`;
export const checkResume = (rid: string) => fetch(`${BASE}/resumes/${rid}/verify`).then((r) => (r.status === 404 ? null : j<ResumeCheck>(r)));
export const uploadResume = (file: File) =>
  file.arrayBuffer().then((buf) =>
    fetch(`${BASE}/profiles/upload?filename=${encodeURIComponent(file.name)}`, { method: "POST", headers: { "Content-Type": "application/pdf" }, body: buf }).then((r) => j<UploadResult>(r)));

/** null when there is no current search yet (the server answers 404). */
export const getGaps = (id: string) => fetch(`${BASE}/profiles/${id}/gaps`).then((r) => (r.status === 404 ? null : j<Gaps>(r)));

// ---- full-resume draft (Build tailored resume)
export class DraftRefusedError extends Error {
  constructor(public refusals: DraftRefusal[]) { super("Some edits aren't supported by your resume."); }
}
export const buildDraft = (id: string, job_id: string) => post(`/profiles/${id}/resume-draft/build`, "POST", { job_id }).then((r) => j<DraftView>(r));
export const getResumeStyle = (id: string) => fetch(`${BASE}/profiles/${id}/resume-style`).then((r) => j<StyleView>(r));
export const getDraft = (id: string, job_id: string) =>
  fetch(`${BASE}/profiles/${id}/resume-draft?job_id=${encodeURIComponent(job_id)}`).then((r) => (r.status === 404 ? null : j<DraftView>(r)));
export const restoreDraft = (id: string, job_id: string) => post(`/profiles/${id}/resume-draft/restore?job_id=${encodeURIComponent(job_id)}`, "POST", {}).then((r) => j<DraftView>(r));
/** "Original vs tailored": plain lines per section. Read-only. */
export const compareDraft = (id: string, job_id: string, draft: ResumeDraft) => post(`/profiles/${id}/resume-draft/compare`, "POST", { job_id, draft }).then((r) => j<CompareView>(r));
export async function saveDraft(id: string, job_id: string, draft: ResumeDraft, base: ResumeDraft): Promise<DraftView> {
  const r = await post(`/profiles/${id}/resume-draft`, "PUT", { job_id, draft, base });
  if (r.status === 422) {
    const d = (await r.clone().json().catch(() => null))?.detail;
    if (d && typeof d === "object" && d.error === "draft_refused") throw new DraftRefusedError(d.refusals);
  }
  return j<DraftView>(r);
}
/** Exports the SAVED draft. Also written to data/private/exports/ by the server; the browser gets the file to download. */
export async function exportDraft(id: string, job_id: string, format: "pdf" | "docx") {
  const r = await post(`/profiles/${id}/resume-draft/export?job_id=${encodeURIComponent(job_id)}&format=${format}`, "POST", {});
  if (r.status === 422) {
    const d = (await r.clone().json().catch(() => null))?.detail;
    if (d && typeof d === "object" && d.error === "draft_refused") throw new DraftRefusedError(d.refusals);
  }
  if (!r.ok) await j(r);
  return { blob: await r.blob(), name: r.headers.get("X-Export-Name") ?? `resume.${format}`, pages: r.headers.get("X-Pages") ? Number(r.headers.get("X-Pages")) : null };
}
