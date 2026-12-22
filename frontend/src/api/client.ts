import type { Candidate, PatchResponse, Profile, ProfilePatch, SearchResponse } from "../types/api";

const BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

/** Thrown for HTTP 409: the client edited or searched with an outdated profile revision. */
export class StaleRevisionError extends Error {
  constructor(public currentRevision: number, message: string) { super(message); }
}

async function j<T>(r: Response): Promise<T> {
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
