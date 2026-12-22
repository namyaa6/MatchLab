/** Drops outdated async responses: only the LATEST request may be shown, and never one for an older profile revision. */
export interface Stamped { request_id: string | null; candidate_revision: number }

export class ResponseGuard {
  private seq = 0;
  private latest = "";
  private revision = 0;

  /** Call right before sending a request (search OR profile save). Anything still in flight becomes outdated. */
  begin(): string {
    this.seq += 1;
    this.latest = `r${this.seq}`;
    return this.latest;
  }

  /** Remember the newest profile revision the UI has seen. */
  seeRevision(r: number): void {
    if (r > this.revision) this.revision = r;
  }

  get currentRevision(): number {
    return this.revision;
  }

  /** True if the response may be shown. */
  accept(resp: Stamped): boolean {
    if (resp.request_id !== this.latest) return false;
    if (resp.candidate_revision < this.revision) return false;
    this.revision = resp.candidate_revision;
    return true;
  }
}
