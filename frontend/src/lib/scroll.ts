/** Smooth-scroll to an element (and optionally move keyboard focus to it). Honours prefers-reduced-motion. */
export function prefersReducedMotion(w: { matchMedia?: (q: string) => { matches: boolean } } | undefined = typeof window === "undefined" ? undefined : window): boolean {
  return !!w?.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

export interface Scrollable { scrollIntoView: (o: { behavior: "smooth" | "auto"; block: "start" }) => void; focus?: (o?: { preventScroll: boolean }) => void }

export function scrollToEl(el: Scrollable | null | undefined, opts: { focus?: boolean; reduced?: boolean } = {}): void {
  if (!el) return;
  const reduced = opts.reduced ?? prefersReducedMotion();
  el.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });   // "auto" = jump, no animation
  if (opts.focus) el.focus?.({ preventScroll: true });                             // scrolling is done above, so focus must not scroll again
}
