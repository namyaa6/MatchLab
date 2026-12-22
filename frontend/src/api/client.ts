import type { Candidate, DecisionResponse, Gaps, Job, Patch, PatchResponse, Profile, ProfilePatch, SearchResponse, TailorResponse } from "../types/api";

const BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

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
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

const post = (path: string, method: string, body: unknown) =>
  fetch(`${BASE}${path}`, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const getCandidates = () => fetch(`${BASE}/candidates`).then((r) => j<Candidate[]>(r));
export const getProfile = (id: string) => fetch(`${BASE}/profiles/${id}`).then((r) => j<Profile>(r));
export const saveProfile = (id: string, patch: ProfilePatch) => post(`/profiles/${id}`, "PATCH", patch).then((r) => j<PatchResponse>(r));

export const search = (candidate_id: string, query: string, page: number, ordering: string, request_id: string, candidate_revision?: number) =>
  post("/search", "POST", { candidate_id, query, page, ordering, request_id, candidate_revision }).then((r) => j<SearchResponse>(r));

/** null when there is no current search yet (the server answers 404). */
export const getGaps = (id: string) => fetch(`${BASE}/profiles/${id}/gaps`).then((r) => (r.status === 404 ? null : j<Gaps>(r)));
export const getJobs = () => fetch(`${BASE}/jobs`).then((r) => j<Job[]>(r));
export const tailor = (id: string, job_id: string) => post(`/profiles/${id}/tailor`, "POST", { job_id }).then((r) => j<TailorResponse>(r));
export const listPatches = (id: string, job_id: string) => fetch(`${BASE}/profiles/${id}/patches?job_id=${job_id}`).then((r) => j<Patch[]>(r));
export const manualPatch = (id: string, bullet_id: string, proposed_text: string, job_id: string) =>
  post(`/profiles/${id}/patches`, "POST", { bullet_id, proposed_text, job_id }).then((r) => j<Patch>(r));
export const decide = (pid: string, decision: "accept" | "reject", expected_revision?: number) =>
  post(`/patches/${pid}/decision`, "POST", { decision, expected_revision }).then((r) => j<DecisionResponse>(r));
