import type { Candidate, SearchResponse } from "../types/api";

const BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

async function j<T>(r: Response): Promise<T> {
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

export const getCandidates = () => fetch(`${BASE}/candidates`).then((r) => j<Candidate[]>(r));

export const search = (candidate_id: string, query: string, page: number, ordering: string) =>
  fetch(`${BASE}/search`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ candidate_id, query, page, ordering }),
  }).then((r) => j<SearchResponse>(r));
