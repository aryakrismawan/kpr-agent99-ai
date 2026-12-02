/** Response shapes produced by backend/app/services/serializers.py and analytics.py. */
export type Role = "admin" | "supervisor" | "sales_agent" | "viewer";

export interface User {
  id: number;
  name: string;
  email: string;
  role: Role;
  is_active: boolean;
  created_at: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export type LeadCategory = "HOT" | "WARM" | "COLD" | "UNSCORED";
export type Eligibility = "ELIGIBLE" | "PENDING_CONSENT" | "DO_NOT_CONTACT" | "INVALID_NUMBER";

export interface Lead {
  id: number;
  full_name: string;
  phone_masked: string;
  phone_number: string | null;
  language_preference: "auto" | "id" | "en";
  mortgage_status: string;
  mortgage_bank: string | null;
  mortgage_duration: number | null;
  remaining_tenure: number | null;
  outstanding_balance: number | null;
  monthly_installment: number | null;
  interest_rate: number | null;
  interest_type: string;
  customer_interest: string;
  lead_score: number | null;
  lead_category: LeadCategory;
  follow_up_consent: boolean | null;
  preferred_callback_time: string | null;
  do_not_contact: boolean;
  contact_eligibility_status: Eligibility;
  follow_up_status: string;
  assigned_agent_id: number | null;
  assigned_agent_name: string | null;
  last_call_at: string | null;
  last_call_outcome: string | null;
  source: string | null;
  mock_scenario: string | null;
  created_at: string;
  updated_at: string;
  next_callback?: Callback | null;
}

export interface TranscriptTurn {
  role: "agent" | "customer";
  text: string;
  timestamp_ms?: number | null;
}

export interface Call {
  id: number;
  lead_id: number;
  lead_name: string | null;
  phone_masked: string | null;
  campaign_id: number | null;
  campaign_name: string | null;
  provider: string;
  provider_call_id: string | null;
  call_status: string;
  call_outcome: string;
  language_detected: string | null;
  call_duration: number | null;
  summary: string | null;
  attempt_number: number;
  is_callback: boolean;
  end_reason: string | null;
  failure_reason: string | null;
  estimated_cost_usd: number | null;
  has_recording: boolean;
  started_at: string | null;
  ended_at: string | null;
  created_at: string;
}

export interface CallDetail extends Call {
  transcript: TranscriptTurn[] | null;
  extracted_data: Record<string, unknown> | null;
  confidence_score: number | null;
  score_breakdown: Record<string, number> | null;
  recording_url: string | null;
}

export interface Qualification {
  id: number;
  lead_id: number;
  call_id: number | null;
  extracted_data: Record<string, unknown>;
  confidence_score: number;
  lead_score: number;
  lead_category: LeadCategory;
  score_breakdown: Record<string, number>;
  extraction_method: string;
  created_at: string;
}

export interface Callback {
  id: number;
  lead_id: number;
  lead_name: string | null;
  call_id: number | null;
  campaign_id: number | null;
  assigned_agent_id: number | null;
  assigned_agent_name: string | null;
  scheduled_at: string;
  callback_type: "AI_RECALL" | "HUMAN_CONSULTATION";
  callback_status: "SCHEDULED" | "COMPLETED" | "CANCELED" | "MISSED";
  notes: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface Consent {
  id: number;
  lead_id: number;
  consent_type: string;
  consent_status: "GRANTED" | "REVOKED" | "NONE";
  consent_source: string;
  call_id: number | null;
  recorded_at: string;
  revoked_at: string | null;
}

export interface Note {
  id: number;
  lead_id: number;
  author_name: string;
  text: string;
  created_at: string;
}

export interface LeadDetail extends Lead {
  calls: Call[];
  qualifications: Qualification[];
  callbacks: Callback[];
  consents: Consent[];
  notes: Note[];
}

export interface CampaignStats {
  assigned_leads: number;
  eligible_leads: number;
  status_counts: Record<string, number>;
  attempts_today: number;
  remaining_today: number;
  active_calls: number;
  calls_total: number;
  answered_total: number;
  qualified_total: number;
  completed_leads: number;
  in_calling_window: boolean;
}

export type CampaignStatus = "DRAFT" | "ACTIVE" | "PAUSED" | "STOPPED" | "COMPLETED";

export interface Campaign {
  id: number;
  campaign_name: string;
  description: string | null;
  daily_call_limit: number;
  calling_start_time: string;
  calling_end_time: string;
  calling_days: number[];
  timezone: string;
  language_mode: "auto" | "id" | "en";
  provider: string;
  max_retries: number;
  retry_interval_minutes: number;
  max_concurrent_calls: number;
  status: CampaignStatus;
  created_at: string;
  started_at: string | null;
  stopped_at: string | null;
  stats: CampaignStats;
}

export interface CampaignLeadRow {
  id: number;
  lead: Lead;
  status: string;
  attempts: number;
  next_attempt_at: string | null;
  priority: number;
  last_outcome: string | null;
  excluded_reason: string | null;
}

export interface Overview {
  total_leads: number;
  eligible_leads: number;
  do_not_contact_leads: number;
  calls_today: number;
  answered_today: number;
  unanswered_today: number;
  in_progress_calls: number;
  calls_total: number;
  answered_total: number;
  connection_rate: number;
  successful_conversations: number;
  successful_conversation_rate: number;
  mortgage_identification_rate: number;
  interested_total: number;
  interested_rate: number;
  qualified_leads: number;
  qualified_rate: number;
  consultation_bookings: number;
  booking_rate: number;
  hot: number;
  warm: number;
  cold: number;
  unscored: number;
  conversion_rate: number;
  avg_call_duration: number;
  estimated_cost_total_usd: number;
  cost_per_successful_conversation_usd: number;
  cost_per_qualified_lead_usd: number;
  demo_mode: boolean;
  voice_provider: string;
}

export interface DailyPoint {
  date: string;
  attempts: number;
  answered: number;
  unanswered: number;
  interested: number;
  qualified: number;
  success_rate: number;
}

export interface ProviderStatus {
  name: string;
  configured: boolean;
  missing: string[];
  implementation_status: string;
  is_real: boolean;
  selected: boolean;
}

export interface ScoringRules {
  active_mortgage: number;
  mortgage_over_2_years: number;
  has_remaining_tenure: number;
  lower_installments: number;
  lower_interest: number;
  refinancing_interest: number;
  consultation_agreed: number;
  hot_min: number;
  warm_min: number;
  cap_not_interested_to_cold: boolean;
}

export interface GeneralDefaults {
  daily_call_limit: number;
  max_retries: number;
  retry_interval_minutes: number;
  max_concurrent_calls: number;
  calling_timezone: string;
  calling_start_time: string;
  calling_end_time: string;
  calling_days: number[];
}

export interface SettingsView {
  app_mode: "demo" | "live";
  app_env: string;
  voice_provider: string;
  real_calls_allowed: boolean;
  recording_enabled: boolean;
  providers: ProviderStatus[];
  company_name: string;
  agent_name: string;
  defaults: GeneralDefaults;
  scoring_rules: ScoringRules;
  data_retention_days: number;
  supported_languages: string[];
  extraction: { mode: string; llm_configured: boolean; llm_active: boolean; model: string };
  task_backend: string;
  scheduler_mode: string;
  require_ai_call_consent: boolean;
  estimated_cost_per_minute_usd: number;
  mock_scenarios: string[];
}

export interface SchedulerStatus {
  mode: string;
  enabled: boolean;
  tick_seconds: number;
  last_tick_at: string | null;
  last_result: { queued: number; skipped: Record<string, number>; swept: number } | null;
  active_campaigns: number;
  in_window_campaigns: number;
}
