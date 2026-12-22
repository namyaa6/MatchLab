import type { Profile, ProfilePatch } from "../types/api";

export interface Draft {
  accepted: Record<string, boolean>;   // skill name -> ticked
  missing: string[];                   // confirmed-missing skills (draft)
  added: string[];                     // skills to add
  availability: string;                // "" = not stated
}

export type PatchBody = Omit<ProfilePatch, "expected_revision" | "request_id">;

export const draftFrom = (p: Profile): Draft => ({
  accepted: Object.fromEntries(p.skills.map((s) => [s.name, s.accepted_by_user])),
  missing: [...p.confirmed_missing_skills],
  added: [],
  availability: p.availability_from ?? "",
});

/** The ONE patch that applies a draft. Only differences from the saved profile are included. */
export function buildPatch(p: Profile, d: Draft): PatchBody {
  const patch: PatchBody = {};
  const accept = p.skills.filter((s) => !s.accepted_by_user && d.accepted[s.name]).map((s) => s.name);
  const unaccept = p.skills.filter((s) => s.accepted_by_user && d.accepted[s.name] === false).map((s) => s.name);
  const confirm = d.missing.filter((m) => !p.confirmed_missing_skills.includes(m));
  const undo = p.confirmed_missing_skills.filter((m) => !d.missing.includes(m));
  if (accept.length) patch.accept_skills = accept;
  if (unaccept.length) patch.unaccept_skills = unaccept;
  if (d.added.length) patch.add_skills = d.added;
  if (confirm.length) patch.confirm_missing = confirm;
  if (undo.length) patch.unconfirm_missing = undo;
  if (d.availability !== (p.availability_from ?? "")) patch.fields = { availability_from: d.availability || null };
  return patch;
}

export const changeCount = (patch: PatchBody): number =>
  (patch.accept_skills?.length ?? 0) + (patch.unaccept_skills?.length ?? 0) + (patch.add_skills?.length ?? 0) +
  (patch.confirm_missing?.length ?? 0) + (patch.unconfirm_missing?.length ?? 0) + (patch.fields ? 1 : 0);
