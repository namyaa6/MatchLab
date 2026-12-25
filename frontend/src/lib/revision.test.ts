// @ts-ignore node built-ins (one test reads a source file)
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getProfile, saveProfile, search, StaleRevisionError } from "../api/client";
import { forgetRevision, getRevision, jobIdForMatch, matchIdForJob, noteRevision, refreshAfterProfileChange, retryOnStale } from "./revision";

/** A fake server with the same contract as the real one: a search or a save made with an outdated revision is a 409 that names the current one. */
function fakeServer() {
  const s = { revision: 1, skills: ["python", "pytorch"], searches: [] as (number | undefined)[], conflicts: 0 };
  const resp = (status: number, body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
  const result = (rev: number) => ({
    candidate_revision: rev, request_id: "r", results: [{ job: { id: "j01" }, record: { id: `m-j01-rev${rev}` } }], needs_verification: [],
  });
  const handler = async (url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : {};
    if (url.endsWith("/search")) {
      s.searches.push(body.candidate_revision);
      if (body.candidate_revision !== undefined && body.candidate_revision !== s.revision) { s.conflicts += 1; return resp(409, { detail: { error: "stale_revision", message: `client has profile revision ${body.candidate_revision}; current is ${s.revision}`, current_revision: s.revision } }); }
      return resp(200, result(s.revision));
    }
    if (init?.method === "PATCH") {
      if (body.expected_revision !== s.revision) { return resp(409, { detail: { error: "stale_revision", message: "outdated", current_revision: s.revision } }); }
      s.revision += 1;
      return resp(200, { profile: { id: "redacted_real", revision: s.revision }, changed: true, refresh_ms: 1, search: null, gaps: null });
    }
    return resp(200, { id: "redacted_real", revision: s.revision });
  };
  return { s, handler };
}

let srv: ReturnType<typeof fakeServer>;
beforeEach(() => { srv = fakeServer(); forgetRevision("redacted_real"); vi.stubGlobal("fetch", (u: string, i?: RequestInit) => srv.handler(String(u), i)); });
afterEach(() => vi.unstubAllGlobals());

const doSearch = (rev: number | undefined) => search("redacted_real", "q", 1, "final", "r", rev);

describe("profile revision stays in sync across Discover, Job detail and the Profile page", () => {
  it("search, open a result, untick PyTorch, return to Discover: refreshed with the new revision, no error, the detail follows", async () => {
    // 1. profile loaded, search made
    noteRevision("redacted_real", (await getProfile("redacted_real")).revision);
    let data = await retryOnStale("redacted_real", doSearch);
    expect(data.candidate_revision).toBe(1);
    // 2. open the Northwind-style result: remember WHICH JOB is open (its match id changes with the revision)
    const openMatch = data.results[0].record.id;
    const openJob = jobIdForMatch(data, openMatch)!;
    expect(openJob).toBe("j01");
    // 3. Profile page: untick PyTorch and apply. The response updates the shared revision.
    const saved = await saveProfile("redacted_real", { expected_revision: getRevision("redacted_real")!, unaccept_skills: ["pytorch"] } as never);
    noteRevision("redacted_real", saved.profile.revision);
    expect(getRevision("redacted_real")).toBe(2);
    // 4. back on Discover: the refresh runs with the NEW revision on the first try (no 409 is ever shown or needed)
    srv.s.searches.length = 0; srv.s.conflicts = 0;
    const r = await refreshAfterProfileChange("redacted_real", { loadProfile: () => getProfile("redacted_real"), search: doSearch, openJob });
    expect(srv.s.searches).toEqual([2]);
    expect(srv.s.conflicts).toBe(0);
    expect(r.data.candidate_revision).toBe(2);
    expect(r.open).toBe("m-j01-rev2");                 // the open detail is swapped for the new revision's record, never the old one
    expect(r.open).not.toBe(openMatch);
  });

  it("the same on restoring the skill (revision 2 -> 3)", async () => {
    noteRevision("redacted_real", 1);
    for (let i = 0; i < 2; i++) {
      const saved = await saveProfile("redacted_real", { expected_revision: getRevision("redacted_real")!, accept_skills: ["pytorch"] } as never);
      noteRevision("redacted_real", saved.profile.revision);
      srv.s.searches.length = 0;
      const r = await refreshAfterProfileChange("redacted_real", { loadProfile: () => getProfile("redacted_real"), search: doSearch, openJob: "j01" });
      expect(srv.s.searches).toEqual([srv.s.revision]);
      expect(r.data.candidate_revision).toBe(srv.s.revision);
    }
    expect(getRevision("redacted_real")).toBe(3);
  });

  it("the OLD behaviour (a revision captured before the change) is the 409 the audit saw", async () => {
    noteRevision("redacted_real", 1);
    const captured = getRevision("redacted_real");                  // what the old render-time closure held
    const saved = await saveProfile("redacted_real", { expected_revision: 1, unaccept_skills: ["pytorch"] } as never);
    noteRevision("redacted_real", saved.profile.revision);
    await expect(doSearch(captured)).rejects.toThrow(/client has profile revision 1; current is 2/);
  });

  it("a 409 on a search is retried once with the revision the server names; a second 409 is shown", async () => {
    noteRevision("redacted_real", 1);
    srv.s.revision = 2;                                              // changed somewhere else
    const data = await retryOnStale("redacted_real", doSearch);
    expect(srv.s.searches).toEqual([1, 2]);
    expect(data.candidate_revision).toBe(2);
    srv.s.searches.length = 0;
    const always = vi.fn().mockRejectedValue(new StaleRevisionError(5, "still outdated"));
    await expect(retryOnStale("redacted_real", always)).rejects.toBeInstanceOf(StaleRevisionError);
    expect(always).toHaveBeenCalledTimes(2);                          // exactly one retry
    const other = vi.fn().mockRejectedValue(new Error("boom"));
    await expect(retryOnStale("redacted_real", other)).rejects.toThrow("boom");
    expect(other).toHaveBeenCalledTimes(1);                           // only revision conflicts are retried
  });

  it("a genuinely concurrent profile edit still gets its 409 (the server's rule is not weakened)", async () => {
    srv.s.revision = 4;
    await expect(saveProfile("redacted_real", { expected_revision: 2 } as never)).rejects.toBeInstanceOf(StaleRevisionError);
  });

  it("a job that is no longer in the results closes the detail instead of leaving the old one", async () => {
    const data = await retryOnStale("redacted_real", doSearch);
    expect(matchIdForJob(data, "j99")).toBeNull();
  });

  it("Discover reads the revision when it sends (not from an old render) and reopens the job", () => {
    const s = readFileSync(new URL("../pages/Discover.tsx", import.meta.url), "utf-8");
    expect(s).toContain("retryOnStale(cand");
    expect(s).not.toMatch(/useState<number \| undefined>\(undefined\);\s*\n.*revision/);
    expect(s).not.toContain("revision, { hard_constraints");
    expect(s).toContain("matchIdForJob(r, openJob.current)");
  });
});
