import { StaleRevisionError } from "../api/client";
import type { SearchResponse } from "../types/api";

/** The newest profile revision the screens have seen, per profile, in ONE place. Every response that carries a revision updates it
 *  (profile load, profile save, search); every request reads it at the moment it is sent, never from an old render. */
const revisions = new Map<string, number>();
export const getRevision = (cand: string): number | undefined => revisions.get(cand);
export const noteRevision = (cand: string, rev: number | null | undefined): void => { if (cand && typeof rev === "number") revisions.set(cand, rev); };
export const forgetRevision = (cand: string): void => { revisions.delete(cand); };

/** Run a call with the current revision. If the server says the revision is outdated (409), take the revision it names and
 *  retry ONCE. A second failure is returned to the caller as an error. Genuinely concurrent edits still get their 409 from the
 *  server; this only stops the screen from asking with a revision it has already outgrown. */
export async function retryOnStale<T>(cand: string, call: (revision: number | undefined) => Promise<T>): Promise<T> {
  try {
    return await call(getRevision(cand));
  } catch (e) {
    if (!(e instanceof StaleRevisionError)) throw e;
    noteRevision(cand, e.currentRevision);
    return call(getRevision(cand));
  }
}

/** After results are refreshed for a new profile revision: the new match id of the job that was open (null = no longer in the results). */
export function matchIdForJob(data: SearchResponse, jobId: string): string | null {
  const h = [...data.results, ...data.needs_verification].find((x) => x.job.id === jobId);
  return h ? h.record.id : null;
}
/** The job a match id belongs to, looked up in the results on screen. */
export function jobIdForMatch(data: SearchResponse | null, matchId: string): string | null {
  if (!data) return null;
  const h = [...data.results, ...data.needs_verification].find((x) => x.record.id === matchId);
  return h ? h.job.id : null;
}

/** The whole "profile changed -> Discover/Job detail refresh" step, in one place so it can be tested with a mocked API. */
export async function refreshAfterProfileChange(cand: string, o: {
  loadProfile: () => Promise<{ revision: number }>;
  search: (revision: number | undefined) => Promise<SearchResponse>;
  openJob: string | null;
}): Promise<{ data: SearchResponse; open: string | null }> {
  noteRevision(cand, (await o.loadProfile()).revision);
  const data = await retryOnStale(cand, o.search);
  noteRevision(cand, data.candidate_revision);
  return { data, open: o.openJob ? matchIdForJob(data, o.openJob) : null };
}
