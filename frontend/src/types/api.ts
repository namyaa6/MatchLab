export type ReqState = "supported" | "partial" | "missing" | "unknown";

export interface Candidate { id: string; revision: number; grad_year: number | null; location: string | null; fixture_type: string; skills: number }
export interface Constraint { key: string; value: unknown; hard: boolean; confirmed_by_user: boolean; source?: string | null }
export interface Intent { id: string; query: string; hard_constraints: Constraint[]; soft_preferences: Constraint[]; notes?: string[] }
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
  group_members: string[]; matched_via: string | null; explanation: string; still_supported_by: string[]
}
export interface MatchRecord {
  id: string; candidate_id: string; component_scores: Record<string, number | null>; fit: number | null; rrf_norm: number | null; score: number | null; fit_label: string
  limited_requirement_info: boolean; unknown_coverage: number | null; eligibility_state: string
  requirement_matches: RequirementMatch[]; matcher_version: string
}
export interface Reason { code: string; severity: string; detail: string }
export interface ConstraintResult { key: string; value: unknown; status: "met" | "needs_check" | "not_met"; reasons: Reason[] }
export interface GateView { state: string; constraints: ConstraintResult[]; checks: Reason[]; query?: string }
export interface MatchDetail {
  record: MatchRecord; job: Job | null; explanation: string[]; stale: boolean; stale_reasons: string[]
  current_candidate_revision: number | null; gate: GateView | null; weights: { fit: number; retrieval: number }
}
export interface Excluded { job: { id: string; title: string; company: string }; reasons: string[]; details?: Record<string, string> }
export interface Hit {
  rank: number; job: Job; record: MatchRecord; explanation: string
  bm25_rank: number | null; semantic_rank: number | null; notes: string[]; verify: string[]
}
export interface SearchResponse {
  intent: Intent; ordering: string; embedder: Embedder; candidate_revision: number; request_id: string | null
  eligible_count: number; needs_verification_count: number; excluded_count: number
  excluded_by_reason: Record<string, number>; total_unique_jobs: number
  suggested_not_applied: Constraint[]; excluded: Excluded[]
  pagination: { page: number; page_size: number; pages: number; total: number }
  results: Hit[]; needs_verification: Hit[]
}

export interface ProfileSkill { name: string; source: string; accepted_by_user: boolean }
export interface Profile {
  id: string; revision: number; skills: ProfileSkill[]; confirmed_missing_skills: string[]
  grad_year: number | null; availability_from: string | null; location: string | null; stale_records: number; resume_id: string | null
  projects: { id: string; title: string; bullets: { id: string; text: string }[] }[]
  experience: { id: string; title: string; bullets: { id: string; text: string }[] }[]
}
export interface ProfilePatch {
  expected_revision: number; request_id?: string
  accept_skills?: string[]; unaccept_skills?: string[]; add_skills?: string[]
  confirm_missing?: string[]; unconfirm_missing?: string[]; fields?: Record<string, unknown>
}
export interface PatchResponse { profile: Profile; changed: boolean; refresh_ms: number | null; search: SearchResponse | null; gaps: Gaps | null }

export interface Role { job_id: string; title: string; company: string }
export interface GapItem {
  id: string; label: string; kind: "single" | "any_of"; members: string[]; state: "missing" | "unknown" | "partial"
  matched_via: string | null; explanation: string; snippets: string[]
  required_in: Role[]; preferred_in: Role[]; required_count: number; preferred_count: number; denominator: number
}
export interface Gaps {
  candidate_id: string; candidate_revision: number; intent_id: string; denominator: number
  eligible_count: number; needs_verification_count: number; excluded_count: number; insufficient_information_roles: number
  scope: string; supported_count: number; requirement_count: number
  missing_confirmed: GapItem[]; unknown: GapItem[]; partial: GapItem[]
}
export interface PatchEvidence { id: string; section: string; parent_id: string | null; text: string }

export interface UploadResult { resume_id: string; sha256: string; candidate_id: string; unparsed: string[]; dropped_contact_lines: number; note: string }
export interface ResumeCheck { resume_id: string; found: boolean; recorded_sha256: string; recomputed_sha256: string; unchanged: boolean }

export interface Prefs {
  role_categories: string[]; roles: string[]; job_types: string[]; workplace: string[]; country: string | null; cities: string[]
  min_stipend_inr_month: number | null; paid_only: boolean
  company_size: string[]; company_funding: string[]; company_business_model: string[]; company_customers: string[]
  hide_unconfirmed_open: boolean
}
export interface Opt { id: string; label: string }
export interface PrefOptions {
  categories: { id: string; label: string; roles: string[] }[]; job_types: Opt[]; workplaces: Opt[]
  company: Record<"size" | "funding" | "business_model" | "customers", Opt[]>; company_attributes_available: boolean
}

export interface DBullet { id: string; text: string; source_id: string | null; bold: string[] }
export interface DItem { id: string; heading: string; sub: string; entry_id: string | null; skills_used: string[]; bullets: DBullet[] }
export interface DSection { id: string; kind: "summary" | "skills" | "education" | "experience" | "projects" | "certifications" | "custom"; title: string; items: DItem[] }
export interface DHeader { name: string; email: string; phone: string; links: string[]; tagline: string; location: string }
export interface ResumeDraft { candidate_id: string; job_id: string; candidate_revision: number; header: DHeader; sections: DSection[] }
export interface DraftView { draft: ResumeDraft; base: ResumeDraft; saved_at: string | null; outdated: boolean; rebuilt?: boolean; backup_saved_at?: string | null }
export interface CompareView { against: "uploaded_resume" | "profile"; note: string; changed: boolean; sections: { id: string; title: string; lines: string[] }[] }
export interface DraftRefusal { section_id: string; item_id: string | null; bullet_id: string | null; field: string; reason: string; message: string }

// Look of a resume (colours, sizes, font names). Style values only; never any resume text.
export interface StyleFont { font: string; bold: boolean; italic: boolean; size: number; color: string }
export interface StyleLabelLine { label: StyleFont; value: StyleFont; separator: string }
export interface ResumeStyle {
  source: "default" | "extracted";
  page: { width: number; height: number; margin_left: number; margin_right: number; margin_top: number; margin_bottom: number };
  columns: number;
  bands: { edge: "top" | "bottom"; offset: number; height: number; color: string }[];
  name: StyleFont & { align: "left" | "center" };
  contact: StyleFont & { separator: string; link_color: string; link_bold: boolean };
  heading: StyleFont & { case: "upper" | "title" | "as_is"; rule: { color: string; thickness: number } | null; space_before: number; space_after: number };
  tagline: StyleFont;
  skill_label: StyleLabelLine; used: StyleLabelLine;
  item: StyleFont; sub: StyleFont & { align: "right" | "inline" }; body: StyleFont & { leading: number };
  bullet: { shape: "square" | "char"; char: string; size: number; color: string; marker_x: number; rise: number; text_indent: number };
  item_gap: number;
}
export interface StyleView { style: ResumeStyle; fonts: Record<string, { pdf: string; word: string }> }
