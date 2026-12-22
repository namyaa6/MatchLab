/** Errors from the API, turned into sentences a person can act on. */
export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) { super(typeof detail === "string" ? detail : `HTTP ${status}`); }
}

export function friendlyError(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 404) return "We couldn't find that. It may have been removed, so try reloading the page.";
    if (e.status === 409) return "This changed somewhere else, so we reloaded the latest version. Please try again.";
    if (e.status === 422) return typeof e.detail === "string" && e.detail ? e.detail : "Something in that request isn't valid. Please check it and try again.";
    if (e.status >= 500) return "The MatchLab server ran into a problem. Please try again in a moment.";
    return "That didn't work. Please try again.";
  }
  if (e instanceof TypeError || (e instanceof Error && /failed to fetch|networkerror|load failed/i.test(e.message))) {
    return "We can't reach the MatchLab server. Check that it is running (port 8000), then try again.";
  }
  if (e instanceof Error && e.message && !/^\d{3} /.test(e.message) && !/^HTTP \d/.test(e.message)) return e.message;
  return "Something went wrong. Please try again.";
}
