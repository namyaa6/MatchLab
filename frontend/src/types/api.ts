export type ReqState = "supported" | "partial" | "missing" | "unknown";

export interface Candidate { id: string; revision: number; grad_year: number | null; location: string | null; fixture_type: string; skills: number }
export interface Constraint { key: string; value: unknown; hard: boolean; confirmed_by_user: boolean }
export interface Intent { id: string; query: string; hard_constraints: Constraint[]; soft_preferences: Constraint[] }
export interface Embedder { name: string; model_id?: string; version?: string; dim: number; is_real: boolean; fallback_reason?: string | null }

export interface Job {
  id: string; title: string; company: string; type: string; location: string | null; work_mode: string | null
  remote_region: string | null; pay_status: string; pay_min: number | null; pay_max: number | null
  currency: string | null; period: string | null; eligible_grad_years: number[]; start_window: string | null
  expires_at: string | null; verification_status: string; checked_at: string | null; source_url: string | null
  revision: number; check_stale: boolean; freshness_reason: string | null
  official_link_status: "none" | "unchecked" | "unconfirmed" | "confirmed" | "mismatch"; apply_url: string | null; official_url: string | null
  fixture_type: string; required_skills: string[]; preferred_skills: string[]
  required_skill_groups: { skills: string[] }[]; required_degree_levels: string[]
}
export interface RequirementMatch {
  requirement_id: string; category: "required" | "preferred"; state: ReqState; snippets: string[]
  group_members: string[]; matched_via: string | null; explanation: string
}
export interface MatchRecord {
  id: string; fit: number | null; rrf_norm: number | null; score: number | null; fit_label: string
  limited_requirement_info: boolean; unknown_coverage: number | null; eligibility_state: string
  requirement_matches: RequirementMatch[]; matcher_version: string
}
export interface Hit {
  rank: number; job: Job; record: MatchRecord; explanation: string
  bm25_rank: number | null; semantic_rank: number | null; notes: string[]; verify: string[]
}
export interface SearchResponse {
  intent: Intent; ordering: string; embedder: Embedder; candidate_revision: number; request_id: string | null
  eligible_count: number; needs_verification_count: number; excluded_count: number
  excluded_by_reason: Record<string, number>; total_unique_jobs: number
  pagination: { page: number; page_size: number; pages: number; total: number }
  results: Hit[]; needs_verification: Hit[]
}

export interface ProfileSkill { name: string; source: string; accepted_by_user: boolean }
export interface Profile {
  id: string; revision: number; skills: ProfileSkill[]; confirmed_missing_skills: string[]
  grad_year: number | null; availability_from: string | null; location: string | null; stale_records: number
}
export interface ProfilePatch {
  expected_revision: number; request_id?: string
  accept_skills?: string[]; unaccept_skills?: string[]; add_skills?: string[]
  confirm_missing?: string[]; unconfirm_missing?: string[]; fields?: Record<string, unknown>
}
export interface PatchResponse { profile: Profile; changed: boolean; refresh_ms: number | null; search: SearchResponse | null }
