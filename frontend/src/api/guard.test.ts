import { describe, expect, it } from "vitest";
import { ResponseGuard } from "./guard";

describe("ResponseGuard", () => {
  it("accepts the latest response", () => {
    const g = new ResponseGuard();
    const id = g.begin();
    expect(g.accept({ request_id: id, candidate_revision: 1 })).toBe(true);
  });

  it("drops a slow response that was overtaken by a newer request", () => {
    const g = new ResponseGuard();
    const slow = g.begin();
    const fast = g.begin();
    expect(g.accept({ request_id: fast, candidate_revision: 1 })).toBe(true);
    expect(g.accept({ request_id: slow, candidate_revision: 1 })).toBe(false);
  });

  it("drops a search response that arrives after a profile save started", () => {
    const g = new ResponseGuard();
    const search = g.begin();
    const save = g.begin();
    expect(g.accept({ request_id: save, candidate_revision: 2 })).toBe(true);
    expect(g.accept({ request_id: search, candidate_revision: 1 })).toBe(false);
  });

  it("drops a response for an older profile revision even if it is the latest request", () => {
    const g = new ResponseGuard();
    g.seeRevision(3);
    const id = g.begin();
    expect(g.accept({ request_id: id, candidate_revision: 2 })).toBe(false);
    expect(g.accept({ request_id: id, candidate_revision: 3 })).toBe(true);
  });

  it("drops responses with no request id", () => {
    const g = new ResponseGuard();
    g.begin();
    expect(g.accept({ request_id: null, candidate_revision: 1 })).toBe(false);
  });
});
