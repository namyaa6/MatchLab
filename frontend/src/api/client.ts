import { ApiError } from "../lib/errors";
import type { Candidate, Constraint, Intent, MatchDetail, ResumeCheck, UploadResult, DecisionResponse, Gaps, Job, Patch, PatchResponse, PrefOptions, Prefs, Profile, ProfilePatch, SearchResponse, TailorResponse } from "../types/api";

export const BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

/** Thrown for HTTP 409: the client edited or searched with an outdated profile revision. */
export class StaleRevisionError extends Error {
  constructor(public currentRevision: number, message: string) { super(message); }
}

/** Thrown for HTTP 422 from tailoring: the edit was refused, with a machine reason and a readable message. */
export class RefusedError extends Error {
  constructor(public reason: string, message: string) { super(message); }
}

async function j<T>(r: Response): Promise<T> {
  if (r.status === 422) {
    const d = (await r.clone().json().catch(() => null))?.detail;
    if (d && typeof d === "object" && d.error === "refused") throw new RefusedError(d.reason, d.message);
  }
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
export const getJobs = () => fetch(`${BASE}/jobs`).then((r) => j<Job[]>(r));
export const tailor = (id: string, job_id: string) => post(`/profiles/${id}/tailor`, "POST", { job_id }).then((r) => j<TailorResponse>(r));
export const listPatches = (id: string, job_id: string) => fetch(`${BASE}/profiles/${id}/patches?job_id=${job_id}`).then((r) => j<Patch[]>(r));
export const manualPatch = (id: string, bullet_id: string, proposed_text: string, job_id: string) =>
  post(`/profiles/${id}/patches`, "POST", { bullet_id, proposed_text, job_id }).then((r) => j<Patch>(r));
export const decide = (pid: string, decision: "accept" | "reject", expected_revision?: number) =>
  post(`/patches/${pid}/decision`, "POST", { decision, expected_revision }).then((r) => j<DecisionResponse>(r));
