import type { ReqState, RequirementMatch } from "../types/api";
import { displayList, displayName, displayRequirement, displaySnippet } from "../lib/display";
import { Badge } from "./ui";

const TONE = { supported: "ok", partial: "warn", missing: "bad", unknown: "neutral" } as const;
const WORD: Record<ReqState, string> = { supported: "Supported", partial: "Partly", missing: "You don't have it", unknown: "Not evidenced yet" };

export const reqName = (m: RequirementMatch) =>
  m.group_members.length ? `Any one of ${displayList(m.group_members)}` : displayRequirement(m.requirement_id);

/** The requirement matrix: one row per requirement with its state and the evidence it rests on. */
export default function RequirementChips({ matches, candidateId }: { matches: RequirementMatch[]; candidateId?: string }) {
  const groups: [string, RequirementMatch[]][] = [["Required", matches.filter((m) => m.category === "required")], ["Preferred", matches.filter((m) => m.category === "preferred")]];
  return (
    <div className="space-y-5">
      {groups.map(([title, rows]) => rows.length > 0 && (
        <div key={title}>
          <h3 className="eyebrow mb-2">{title}</h3>
          <ul className="divide-y divide-line rounded-[var(--radius-card)] border border-line bg-card">
            {rows.map((m) => (
              <li key={m.category + m.requirement_id} className="space-y-1 px-4 py-3 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium">{reqName(m)}</span>
                  <Badge tone={TONE[m.state]}>{WORD[m.state]}{m.matched_via ? ` (via ${displayName(m.matched_via)})` : ""}</Badge>
                </div>
                {m.state === "supported" && m.still_supported_by.length > 0 && (
                  <p className="text-warn text-xs">Still shown as supported by {m.still_supported_by.join(" and ")}. Use “I don't have this” to exclude it.</p>
                )}
                {m.snippets.slice(0, 2).map((s, i) => <p key={i} className="muted border-l-2 border-line pl-3 text-xs">{displaySnippet(s, candidateId)}</p>)}
                {m.snippets.length === 0 && m.state !== "missing" && <p className="muted text-xs">No evidence in your profile for this yet.</p>}
                {m.state === "missing" && <p className="muted text-xs">You told us you don't have this.</p>}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}
