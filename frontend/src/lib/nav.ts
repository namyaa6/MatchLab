export type Tab = "discover" | "gaps" | "profile";
export const TABS: readonly (readonly [Tab, string])[] = [["discover", "Discover"], ["gaps", "Skill gaps"], ["profile", "Profile"]];

/** The old "Tailor resume" address (path or hash) no longer exists: send people to Discover. Anything else opens Discover too. */
export function resolveTab(pathname: string, hash: string): { tab: Tab; redirected: boolean } {
  const old = /(^|[/#])tailor(\b|$)/i.test(pathname) || /tailor/i.test(hash);
  return { tab: "discover", redirected: old };
}
