export const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type LanguageKey =
  | "hinglish"
  | "english"
  | "hindi"
  | "tamil"
  | "telugu"
  | "kannada"
  | "bengali"
  | "marathi"
  | "gujarati"
  | "malayalam"
  | "punjabi"
  | "odia";

export interface SupportedLanguageOption {
  code: LanguageKey;
  label: string;
  native_label: string;
  bcp47: string;
  stt_mode: string;
  featured: boolean;
}

export interface ArchetypeOption {
  key: string;
  label: string;
  convertibility: string;
  summary: string;
}

export interface DocCitationItem {
  kind: "confirmed" | "mismatch" | string;
  metric: string;
  spoken_value: string;
  doc_value: string;
  filename: string;
  chunk_idx: number;
  excerpt: string;
}

export interface DocVerificationDetail {
  status: "confirmed" | "mismatch" | "referenced" | null;
  summary: string;
  citations: DocCitationItem[];
}

export interface MethodologyStage {
  key: string;
  label: string;
  framework_tag: string;
  score: number;
  status: "strong" | "partial" | "missed" | string;
  evidence_turn_indices: number[];
  evidence_summary: string;
}

export interface MethodologyScorecard {
  overall_score: number;
  grade: "S" | "A" | "B" | "C" | "D" | string;
  framework_summary: string;
  stages: MethodologyStage[];
}

export interface FollowUpArtifacts {
  recommended_drill: {
    skill_key: string;
    skill_label: string;
    title: string;
    archetype_override: string;
    difficulty: "easy" | "medium" | "hard";
    goal_tip: string;
  };
  whatsapp_recap: string;
  email_subject: string;
  email_body: string;
}

export interface RagAuditSummary {
  documents_shared: number;
  confirmed_claims: number;
  mismatched_claims: number;
  events: Array<{
    turn_index: number;
    status: string;
    summary: string;
    citations?: DocCitationItem[];
  }>;
}

export interface SarvamTelemetry {
  llm_calls: number;
  token_factory_calls: number;
  prism_calls: number;
  stt_requests: number;
  tts_requests: number;
  translate_requests: number;
  doc_ai_pages: number;
  dictate_requests?: number;
  voice_agent_events?: number;
  content_studio_ops?: number;
  cowork_mcp_calls?: number;
}

export interface ClonedVoiceItem {
  voice_id: string;
  name: string;
  description?: string;
  created_at?: string;
  provider?: string;
}

export interface CoworkManifestTool {
  name: string;
  description: string;
  inputSchema?: Record<string, unknown>;
}

export interface CoworkManifestPrompt {
  title?: string;
  label?: string;
  prompt: string;
}

export interface CoworkManifestResponse {
  mcp_url: string;
  protocol: string;
  secret_configured?: boolean;
  tools: CoworkManifestTool[];
  prompts?: CoworkManifestPrompt[];
  sample_prompts?: CoworkManifestPrompt[];
}

export interface CoworkActionItem {
  status?: "draft" | "shared" | "already_shared" | "private" | "cancelled";
  shared_files?: string[];
  shared_rag_docs?: SessionDocumentItem[];
  id: string;
  channel: "email" | "whatsapp" | "calendar" | string;
  recipient_name: string;
  recipient_email: string | null;
  subject: string;
  body: string;
  summary_for_buyer: string;
  mailto_url: string | null;
  whatsapp_url: string | null;
  ics_content: string | null;
  provider: string;
  buyer_notified: boolean;
  created_at: string;
}

export interface DictatedNote {
  id: string;
  formatted_text: string;
  raw_transcript: string;
  corrections?: unknown[];
  language_code: string;
  model: string;
  provider: string;
  latency_ms: number;
  created_at: string;
}

export interface SarvamStackBadge {
  product: string;
  key: string;
  active: boolean;
}

export interface VoiceAgentHandoff {
  session_id: string;
  language_code: string;
  coach_script: string;
  focus_skill: string;
  drill_title: string;
  webhook_tools: string[];
  agent_ready: boolean;
}

export interface CoachBriefingResponse {
  coach_script: string;
  recommended_drill?: SkillSummary["recommended_next_drill"];
  session_id?: string | null;
  audio_base64?: string | null;
  audio_mime_type?: string;
  use_browser_speech_fallback: boolean;
  provider: string;
  webhook_url: string;
}

export interface SkillMetric {
  key: string;
  label: string;
  short_label: string;
  score: number;
  rated: boolean;
}

export interface SkillSummary {
  completed_sessions: number;
  overall_mastery: number;
  level_title: string;
  practice_streak_days: number;
  skills: SkillMetric[];
  recommended_next_drill: {
    skill_key: string;
    skill_label: string;
    title: string;
    archetype_override: string;
    difficulty: "easy" | "medium" | "hard";
    goal_tip: string;
  };
}

export interface TranslatedDebriefResponse {
  session_id: string;
  target_language_code: string;
  what_went_well: Array<{
    turn_index: number;
    quote: string;
    insight: string;
  }>;
  mistakes_and_missed_opportunities: Array<{
    turn_index: number;
    quote: string;
    what_went_wrong?: string;
    insight?: string;
  }>;
  what_to_say_instead: Array<{
    turn_index: number;
    original_quote: string;
    better_response: string;
    why_it_works: string;
  }>;
}

export interface UserQuotaUsage {
  sessions_today: number;
  turns_today: number;
  tts_chars_today: number;
  translates_today: number;
  custom_products_total: number;
  sarvam_credits_used?: number;
}

export interface UserPermissions {
  private_coaching?: boolean;
  coaching_eligible?: boolean;
  is_full_access: boolean;
  can_access_admin: boolean;
  can_use_voice_api: boolean;
  can_use_elevenlabs: boolean;
}

export interface UserQuotas {
  daily_session_limit: number | null;
  daily_turn_limit: number | null;
  daily_tts_char_limit: number | null;
  daily_translate_limit: number | null;
  max_custom_products: number | null;
  sarvam_credit_limit?: number | null;
  usage?: UserQuotaUsage | null;
}

export interface AuthUser {
  id: string;
  username: string | null;
  email: string | null;
  display_name: string;
  role: string;
  access_tier: "full" | "limited" | string;
  is_active: boolean;
  voice_recording_consent: boolean;
  last_login_at: string | null;
  created_at: string | null;
  permissions: UserPermissions;
  quotas: UserQuotas;
}

export type ProviderModeKey =
  | "gemini_live_webrtc"
  | "gemini_duplex_webrtc"
  | "gemini_all"
  | "hybrid_cf_gemini"
  | "gemini_sarvam_voice"
  | "legacy";

export interface ProviderComponentStatus {
  provider: string;
  model: string;
  configured: boolean;
}

export interface ProviderModeInfo {
  id: ProviderModeKey;
  option_number: string;
  route_group?: string;
  badge: string;
  label: string;
  tagline: string;
  accent: "sky" | "violet" | "emerald" | "amber" | "slate" | string;
  transport?: "webrtc" | "cascaded";
  live_model?: string | null;
  ready: boolean;
  missing_keys: string[];
  components: {
    brain: ProviderComponentStatus;
    stt: ProviderComponentStatus;
    tts: ProviderComponentStatus;
  };
}

export interface ActualProviders {
  brain?: string;
  stt?: string;
  tts?: string;
}

export interface SystemStatus {
  learner: {
    id: string;
    username?: string | null;
    email?: string | null;
    display_name: string;
    role?: string;
    access_tier?: string;
    mode: string;
    voice_recording_consent: boolean;
  };
  account?: AuthUser;
  providers_configured: {
    sarvam_voice: boolean;
    voice_widget?: boolean;
    sarvam_llm?: boolean;
    elevenlabs_voice: boolean;
    gemini_llm: boolean;
    gemini_voice?: boolean;
    cloudflare_whisper?: boolean;
    groq_llm_and_whisper: boolean;
    default_voice_strategy: string;
    llm_primary_provider?: string;
    default_provider_mode?: ProviderModeKey;
  };
  default_provider_mode?: ProviderModeKey;
  provider_modes?: ProviderModeInfo[];
  sarvam_models?: {
    llm: string;
    prism?: string;
    token_factory?: string;
    stt: string;
    tts: string;
    tts_beta_active?: boolean;
    translate: string;
    doc_ai?: string;
    dictate?: string;
    voice_agents?: string;
    content_studio?: string;
    cowork?: string;
  };
  supported_languages?: SupportedLanguageOption[];
  archetypes?: ArchetypeOption[];
  sarvam_telemetry?: SarvamTelemetry;
  skill_summary?: SkillSummary;
  credits_meter: {
    sarvam_chars_used: number;
    sarvam_chars_limit: number;
    elevenlabs_chars_used: number;
    elevenlabs_chars_limit: number;
    llm_turns_used: number;
    daily_llm_turn_limit: number;
    elevenlabs_license_note: string;
  };
  avg_latency_ms: {
    stt_ms: number;
    llm_ms: number;
    tts_ms: number;
  };
}

export interface ProductPlaybook {
  id: string;
  name: string;
  category: string;
  selling_price: number;
  currency: string;
  short_description: string;
  target_buyer_summary: string;
  verified_facts?: Record<string, unknown>;
  inferred_assumptions?: Record<string, unknown>;
  is_builtin_template: boolean;
}

export interface OnboardingQuestion {
  id: string;
  question: string;
  placeholder: string;
  fact_key: string;
}

export interface OnboardingQuestionsResponse {
  questions: OnboardingQuestion[];
  llm_provider: string;
  is_fallback: boolean;
}

export interface LeadCard {
  level: string;
  full_name: string;
  age?: number;
  profession?: string;
  city?: string;
  lead_source: string;
  background_summary?: string;
  known_requirement?: string;
  preferred_language?: string;
}

export interface PinnedVoice {
  provider: string;
  voice_id: string;
  voice_label: string;
  gender: string;
  language_code: string;
}

export interface RelationshipMemoryEntry {
  call_number: number;
  days_since_call: number;
  outcome: string;
  lowest_price_offered: number | null;
  summary_text: string;
}

export interface PersonaSelfMemory {
  buying_for: string;
  current_situation: string;
  specific_pain_point: string;
  daily_context: string;
  family_or_team_context: string;
  current_alternative_used: string;
  personal_facts_disclosed: string[];
}

export interface SessionTurnRecord {
  turn_index: number;
  speaker: "trainee" | "customer";
  transcript: string;
  detected_price_offer?: number | null;
  stt_latency_ms?: number;
  llm_latency_ms?: number;
  ttfa_ms?: number;
  tts_latency_ms?: number;
  llm_provider?: string;
  is_fallback?: boolean;
  speculative_hit?: boolean;
  rubric_tags?: string[];
  doc_verification_status?: "confirmed" | "mismatch" | "referenced" | null;
  doc_verification_detail?: DocVerificationDetail | null;
  prism_scores?: Record<string, number>;
}

export interface SessionDocumentItem {
  id: string;
  filename: string;
  provider: string;
  chunk_count: number;
  preview: string;
  created_at: string | null;
}

export interface SessionStateResponse {
  challenge_tip?: string | null;
  session_id: string;
  status: string;
  final_outcome: string;
  call_type?: "cold_call" | "warm_inbound";
  is_practice_branch?: boolean;
  parent_session_id?: string | null;
  branch_from_turn_index?: number | null;
  call_number?: number;
  days_elapsed?: number | null;
  relationship_memory?: RelationshipMemoryEntry[];
  self_memory_active?: boolean;
  product: {
    id: string;
    name: string;
    selling_price: number;
    short_description: string;
    verified_facts?: Record<string, unknown>;
  };
  lead_card: LeadCard;
  pinned_voice: PinnedVoice;
  provider_mode?: ProviderModeKey;
  provider_mode_info?: ProviderModeInfo;
  live_mood_indicator: string;
  turns: SessionTurnRecord[];
}

export interface FollowUpSessionResponse {
  session_id: string;
  status: string;
  parent_session_id: string;
  is_practice_branch: boolean;
  call_number: number;
  days_elapsed: number;
  relationship_memory: RelationshipMemoryEntry[];
  self_memory_active: boolean;
  product: {
    id: string;
    name: string;
    selling_price: number;
    short_description: string;
    verified_facts?: Record<string, unknown>;
  };
  lead_card: LeadCard;
  pinned_voice: PinnedVoice;
  opening_turn: SessionTurnRecord & {
    audio_base64?: string | null;
    audio_mime_type?: string;
    use_browser_speech_fallback?: boolean;
  };
}

export interface BranchSessionResponse {
  session_id: string;
  status: string;
  is_practice_branch: boolean;
  parent_session_id: string;
  branch_from_turn_index: number;
  self_memory_active: boolean;
  product: {
    id: string;
    name: string;
    selling_price: number;
    short_description: string;
    verified_facts?: Record<string, unknown>;
  };
  lead_card: LeadCard;
  pinned_voice: PinnedVoice;
  provider_mode?: ProviderModeKey;
  provider_mode_info?: ProviderModeInfo;
  live_mood_indicator: string;
  turns: SessionTurnRecord[];
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function apiFetch(input: string, init: RequestInit = {}): Promise<Response> {
  const signal =
    init.signal ??
    (typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function"
      ? AbortSignal.timeout(30000)
      : undefined);
  return fetch(input, {
    ...init,
    signal,
    credentials: "include",
  });
}

export async function throwApiError(res: Response, fallback: string): Promise<never> {
  const msg = await extractApiError(res, fallback);
  throw new ApiError(msg, res.status);
}

export async function extractApiError(res: Response, fallback: string): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body?.detail === "string" && body.detail.trim()) {
      return body.detail;
    }
    if (Array.isArray(body?.detail) && body.detail.length > 0) {
      const msgs = body.detail
        .map((item: { loc?: unknown[]; msg?: string }) => {
          const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : null;
          const cleanField = typeof field === "string" ? field.replace(/_/g, " ") : null;
          return cleanField && item.msg ? `${cleanField}: ${item.msg}` : item.msg;
        })
        .filter(Boolean);
      if (msgs.length > 0) return msgs.join("; ");
    }
  } catch {
    // Response body is not JSON
  }
  return `${fallback} (HTTP ${res.status})`;
}

export async function loginUser(identifier: string, password: string): Promise<{ user: AuthUser }> {
  const res = await apiFetch(`${API_BASE}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ identifier, password }),
  });
  if (!res.ok) await throwApiError(res, "Sign in failed");
  return res.json();
}

export async function loginDemoUser(): Promise<{ user: AuthUser }> {
  const res = await apiFetch(`${API_BASE}/api/auth/demo-login`, {
    method: "POST",
  });
  if (!res.ok) await throwApiError(res, "Demo sign in failed");
  return res.json();
}

export async function logoutUser(logoutAll = false): Promise<void> {
  await apiFetch(`${API_BASE}/api/auth/logout`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ logout_all: logoutAll }),
  });
}

export async function fetchCurrentUser(): Promise<AuthUser> {
  const res = await apiFetch(`${API_BASE}/api/auth/me`, { cache: "no-store" });
  if (!res.ok) await throwApiError(res, "Not signed in");
  return res.json();
}

export async function changePassword(currentPassword: string, newPassword: string): Promise<void> {
  const res = await apiFetch(`${API_BASE}/api/auth/change-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
  if (!res.ok) await throwApiError(res, "Failed to update password");
}

export async function fetchAdminUsers(): Promise<{ users: AuthUser[] }> {
  const res = await apiFetch(`${API_BASE}/api/admin/users`, { cache: "no-store" });
  if (!res.ok) await throwApiError(res, "Failed to load accounts");
  return res.json();
}

export async function createAdminUser(payload: {
  private_coaching?: boolean;
  username: string;
  email: string;
  display_name: string;
  password: string;
  role: "admin" | "limited";
  daily_session_limit?: number | null;
  daily_turn_limit?: number | null;
  daily_tts_char_limit?: number | null;
  daily_translate_limit?: number | null;
  max_custom_products?: number | null;
  sarvam_credit_limit?: number | null;
}): Promise<{ user: AuthUser }> {
  const res = await apiFetch(`${API_BASE}/api/admin/users`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await throwApiError(res, "Failed to create account");
  return res.json();
}

export async function updateAdminUser(
  userId: string,
  payload: {
    display_name?: string;
    role?: "admin" | "limited";
    is_active?: boolean;
    private_coaching?: boolean;
    password?: string;
    daily_session_limit?: number | null;
    daily_turn_limit?: number | null;
    daily_tts_char_limit?: number | null;
    daily_translate_limit?: number | null;
    max_custom_products?: number | null;
    sarvam_credit_limit?: number | null;
  }
): Promise<{ user: AuthUser }> {
  const res = await apiFetch(`${API_BASE}/api/admin/users/${userId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await throwApiError(res, "Failed to update account");
  return res.json();
}

export async function fetchSystemStatus(): Promise<SystemStatus> {
  const res = await apiFetch(`${API_BASE}/api/system/status`, { cache: "no-store" });
  if (!res.ok) await throwApiError(res, "Failed to load system status");
  return res.json();
}

export async function updateConsent(consent: boolean): Promise<void> {
  const res = await apiFetch(`${API_BASE}/api/system/consent`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ voice_recording_consent: consent }),
  });
  if (!res.ok) await throwApiError(res, "Failed to save consent preference");
}

export async function fetchProducts(): Promise<ProductPlaybook[]> {
  const res = await apiFetch(`${API_BASE}/api/products`, { cache: "no-store" });
  if (!res.ok) await throwApiError(res, "Failed to load products");
  return res.json();
}

export async function createCustomProduct(payload: {
  name: string;
  category: string;
  selling_price: number;
  short_description: string;
  target_buyer_summary: string;
  key_usp_or_proof: string;
  main_competitor_name: string;
  main_competitor_price?: number;
}): Promise<ProductPlaybook> {
  const res = await apiFetch(`${API_BASE}/api/products`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await throwApiError(res, "Failed to create custom product");
  return res.json();
}

export async function generateOnboardingQuestions(payload: {
  name: string;
  selling_price: number;
  short_description: string;
  category: string;
}): Promise<OnboardingQuestionsResponse> {
  const res = await apiFetch(`${API_BASE}/api/products/onboarding/questions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await throwApiError(res, "Failed to generate tailored questions");
  return res.json();
}

export async function finalizeGuidedProduct(payload: {
  name: string;
  selling_price: number;
  short_description: string;
  category: string;
  target_buyer_summary?: string;
  answers: { id: string; question: string; answer: string }[];
}): Promise<ProductPlaybook> {
  const res = await apiFetch(`${API_BASE}/api/products/onboarding/finalize`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await throwApiError(res, "Failed to finalize product playbook");
  return res.json();
}

const inFlightEndRequests = new Map<string, Promise<void>>();
const inFlightDebriefRequests = new Map<string, Promise<unknown>>();
const inFlightSessionRequests = new Map<string, Promise<SessionStateResponse>>();

export interface LiveWebRTCBootstrapResponse {
  audio_transport?: 'pcm' | 'webrtc';
  interaction_id: string;
  auth_token: string;
  expires_at?: string | null;
  model: string;
  voice: string;
  language: string;
  is_duplex: boolean;
  provider_mode: ProviderModeKey;
}

export interface LiveWebRTCSyncResponse {
  turn_index: number;
  speaker: "trainee" | "customer";
  transcript: string;
  live_mood_indicator: string;
  coach_whisper: string;
  doc_verification_status?: "confirmed" | "mismatch" | "referenced" | null;
  doc_verification_detail?: DocVerificationDetail | null;
  call_ended: boolean;
  outcome: string;
  provider_mode: ProviderModeKey;
  actual_providers: ActualProviders;
}

export async function bootstrapLiveWebRTC(
  sessionId: string,
  modeOverride?: "gemini_live_webrtc" | "gemini_duplex_webrtc"
): Promise<LiveWebRTCBootstrapResponse> {
  const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/live-webrtc/bootstrap`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    signal: AbortSignal.timeout(14000),
    body: JSON.stringify({
      mode_override: modeOverride,
      audio_transport: typeof AudioWorkletNode === "function" && modeOverride !== "gemini_duplex_webrtc" ? "pcm" : "webrtc",
    }),
  });
  if (!res.ok) await throwApiError(res, "Failed to bootstrap Gemini Live WebRTC session");
  return res.json();
}

export async function executeLiveWebRTCToolCall(
  sessionId: string,
  payload: { call_id: string; name: string; arguments: Record<string, unknown> }
): Promise<{ call_id: string; name: string; result: Record<string, unknown> }> {
  const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/live-webrtc/tool-call`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await throwApiError(res, "Failed to evaluate buyer deal state");
  return res.json();
}

export async function syncLiveWebRTCTurn(
  sessionId: string,
  payload: {
    event_id: string;
    speaker: "trainee" | "customer";
    transcript: string;
    interrupted?: boolean;
    latency_ms?: number;
  }
): Promise<LiveWebRTCSyncResponse> {
  const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/live-webrtc/sync-turn`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(10000),
  });
  if (!res.ok) await throwApiError(res, "Failed to sync WebRTC turn");
  return res.json();
}

export async function fetchSessionState(sessionId: string): Promise<SessionStateResponse> {
  const existing = inFlightSessionRequests.get(sessionId);
  if (existing) return existing;

  const promise = (async () => {
    const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}`, { cache: "no-store" });
    if (!res.ok) await throwApiError(res, "Failed to load session");
    return (await res.json()) as SessionStateResponse;
  })().finally(() => {
    inFlightSessionRequests.delete(sessionId);
  });

  inFlightSessionRequests.set(sessionId, promise);
  return promise;
}

export async function endSession(sessionId: string, wav?: string, joins: number[] = []): Promise<void> {
  const existing = inFlightEndRequests.get(sessionId);
  if (existing) return existing;

  const promise = (async () => {
    const url = API_BASE + "/api/sessions/" + sessionId + "/end";
    let res = await apiFetch(url, wav === undefined ? { method: "POST" } : {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ consent: true, wav, joins }),
      signal: AbortSignal.timeout(90000),
    });
    if (wav !== undefined && [413, 422].includes(res.status)) res = await apiFetch(url, { method: "POST" });
    if (!res.ok) await throwApiError(res, "Failed to end session");
  })().finally(() => {
    inFlightEndRequests.delete(sessionId);
  });

  inFlightEndRequests.set(sessionId, promise);
  return promise;
}

export async function fetchDebriefReport<T>(sessionId: string): Promise<T> {
  const existing = inFlightDebriefRequests.get(sessionId);
  if (existing) return existing as Promise<T>;

  const promise = (async () => {
    const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/debrief`, { cache: "no-store" });
    if (!res.ok) await throwApiError(res, "Could not load debrief");
    return (await res.json()) as T;
  })().finally(() => {
    inFlightDebriefRequests.delete(sessionId);
  });

  inFlightDebriefRequests.set(sessionId, promise);
  return promise;
}

export async function createFollowUpSession(
  sessionId: string,
  payload: { days_elapsed: number; voice_strategy?: string | null; tts_mode?: "quality" | "fast" }
): Promise<FollowUpSessionResponse> {
  const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/followup`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await throwApiError(res, "Failed to launch follow-up call");
  return res.json();
}

export async function createBranchSession(
  sessionId: string,
  payload: { branch_from_turn_index: number; voice_strategy?: string | null; tts_mode?: "quality" | "fast" }
): Promise<BranchSessionResponse> {
  const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/branch`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await throwApiError(res, "Failed to create practice branch");
  return res.json();
}

export async function speculateTurn(
  sessionId: string,
  payload: {
    utterance_id: string;
    partial_transcript?: string;
    is_micro_pause: boolean;
    audio_file?: Blob;
    replace_rolling?: boolean;
    signal?: AbortSignal;
  }
): Promise<{ status: string; rolling_transcript: string } | null> {
  try {
    const form = new FormData();
    form.append("utterance_id", payload.utterance_id);
    if (payload.partial_transcript !== undefined) {
      form.append("partial_transcript", payload.partial_transcript);
    }
    form.append("is_micro_pause", payload.is_micro_pause ? "true" : "false");
    if (payload.replace_rolling) {
      form.append("replace_rolling", "true");
    }
    if (payload.audio_file) {
      const mime = (payload.audio_file.type || "").toLowerCase();
      const ext = mime.includes("mp4") ? "mp4" : mime.includes("ogg") ? "ogg" : mime.includes("wav") ? "wav" : "webm";
      form.append("audio_file", payload.audio_file, `chunk.${ext}`);
    }
    const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/turn/speculate`, {
      signal: payload.signal,
      method: "POST",
      body: form,
    });
    if (!res.ok) return null;
    const data = await res.json();
    return {
      status: String(data?.status || "buffered"),
      rolling_transcript: String(data?.rolling_transcript || ""),
    };
  } catch {
    // Speculative pre-warming is best-effort; never interrupt user speech on failure
    return null;
  }
}

export async function deleteSession(sessionId: string): Promise<void> {
  const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}`, { method: "DELETE" });
  if (!res.ok) await throwApiError(res, "Failed to delete session");
}

export interface ParsedProductDocumentResponse {
  filename: string;
  provider: "sarvam_doc_ai" | "local_text_fallback" | string;
  extract_provider: string;
  extracted_text_preview: string;
  suggested_product: {
    name: string;
    category: string;
    selling_price: number;
    short_description: string;
    key_usp_or_proof: string;
    main_competitor_name: string;
    main_competitor_price: number | null;
  };
}

export async function parseProductDocument(file: File): Promise<ParsedProductDocumentResponse> {
  const form = new FormData();
  form.append("file", file, file.name);
  const res = await apiFetch(`${API_BASE}/api/products/document/parse`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) await throwApiError(res, "Failed to parse document");
  return res.json();
}

export async function fetchSessionDocuments(sessionId: string): Promise<SessionDocumentItem[]> {
  const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/documents`, { cache: "no-store" });
  if (!res.ok) return [];
  return res.json();
}

export async function uploadSessionDocument(sessionId: string, file: File): Promise<SessionDocumentItem> {
  const form = new FormData();
  form.append("file", file, file.name);
  const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/documents`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) await throwApiError(res, "Failed to share document");
  return res.json();
}

export async function translateDebrief(
  sessionId: string,
  targetLanguageCode: string
): Promise<TranslatedDebriefResponse> {
  const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/debrief/translate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target_language_code: targetLanguageCode }),
  });
  if (!res.ok) await throwApiError(res, "Failed to translate coaching report");
  return res.json();
}

export async function dictateDebriefNote(
  sessionId: string,
  audioBlob: Blob | File,
  languageCode: string = "auto"
): Promise<{ note: DictatedNote; dictated_notes: DictatedNote[] }> {
  const form = new FormData();
  const filename = audioBlob instanceof File ? audioBlob.name : "note.webm";
  form.append("audio_file", audioBlob, filename);
  form.append("language_code", languageCode);
  const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/debrief/dictate`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) await throwApiError(res, "Voice dictation failed");
  return res.json();
}

export async function fetchSamvaadBlueprint(languageCode: string = "hi-IN"): Promise<{
  webhook_url: string;
  playbooks_count: number;
  blueprint: Record<string, unknown>;
}> {
  const res = await apiFetch(
    `${API_BASE}/api/voice-agents/blueprint?language_code=${encodeURIComponent(languageCode)}`
  );
  if (!res.ok) await throwApiError(res, "Failed to load Samvaad blueprint");
  return res.json();
}

export async function testSamvaadCoachTool(
  tool: "get_latest_debrief" | "get_recommended_drill" | "list_playbooks" | "on_start" = "get_recommended_drill"
): Promise<{ ok: boolean; action: string; speech_summary?: string; speech_prompt?: string }> {
  const res = await apiFetch(`${API_BASE}/api/voice-agents/webhook`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tool }),
  });
  if (!res.ok) await throwApiError(res, "Samvaad webhook call failed");
  return res.json();
}

export async function requestVoiceCoachBriefing(opts: {
  language_code?: string;
  silent_dev?: boolean;
  session_id?: string | null;
  tts_mode?: "quality" | "fast";
}): Promise<CoachBriefingResponse> {
  const res = await apiFetch(`${API_BASE}/api/voice-agents/coach-briefing`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      language_code: opts.language_code ?? "hinglish",
      silent_dev: opts.silent_dev ?? false,
      session_id: opts.session_id ?? null,
      tts_mode: opts.tts_mode ?? "fast",
    }),
  });
  if (!res.ok) await throwApiError(res, "Failed to generate voice coach briefing");
  return res.json();
}

export async function fetchClonedVoices(): Promise<{
  voices: ClonedVoiceItem[];
  provider: string;
}> {
  const res = await apiFetch(`${API_BASE}/api/content-studio/voices`, {
    cache: "no-store",
  });
  if (!res.ok) await throwApiError(res, "Failed to load cloned voices");
  return res.json();
}

export async function createClonedVoice(
  file: File | Blob,
  name: string,
  description: string = "",
  language = "en-IN"
): Promise<
  Partial<ClonedVoiceItem> & {
    ok?: boolean;
    status?: string;
    message?: string;
    voice?: ClonedVoiceItem;
  }
> {
  const form = new FormData();
  const filename = file instanceof File ? file.name : "sample.wav";
  form.append("audio_file", file, filename);
  form.append("name", name);
  form.append("language", language);
  if (description) form.append("description", description);
  const res = await apiFetch(`${API_BASE}/api/content-studio/voices`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) await throwApiError(res, "Failed to clone voice");
  return res.json();
}

export async function previewClonedVoice(opts: {
  voice_id: string;
  text: string;
  language_code?: string;
  silent_dev?: boolean;
}): Promise<{
  audio_base64?: string | null;
  audio_mime_type?: string;
  use_browser_speech_fallback: boolean;
  provider?: string;
  latency_ms?: number;
}> {
  const res = await apiFetch(`${API_BASE}/api/content-studio/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      voice_id: opts.voice_id,
      text: opts.text,
      language_code: opts.language_code ?? "hi-IN",
      silent_dev: opts.silent_dev ?? false,
    }),
  });
  if (!res.ok) await throwApiError(res, "Failed to preview cloned voice");
  return res.json();
}

export async function deleteClonedVoice(
  voiceId: string
): Promise<{ ok?: boolean; status?: string; message?: string }> {
  const res = await apiFetch(
    `${API_BASE}/api/content-studio/voices/${encodeURIComponent(voiceId)}`,
    { method: "DELETE" }
  );
  if (!res.ok) await throwApiError(res, "Failed to delete cloned voice");
  return res.json().catch(() => ({ ok: true }));
}

export async function fetchCoworkManifest(): Promise<CoworkManifestResponse> {
  const res = await apiFetch(`${API_BASE}/api/cowork/manifest`, {
    cache: "no-store",
  });
  if (!res.ok) await throwApiError(res, "Failed to load Cowork MCP manifest");
  return res.json();
}

export async function executeCoworkAction(
  sessionId: string,
  payload: {
    instruction: string;
    channel?: "auto" | "email" | "whatsapp" | "calendar";
    recipient_email?: string | null;
  }
): Promise<{
  action: CoworkActionItem;
  actions?: CoworkActionItem[];
}> {
  const res = await apiFetch(
    `${API_BASE}/api/cowork/sessions/${encodeURIComponent(sessionId)}/action`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        instruction: payload.instruction,
        channel: payload.channel ?? "auto",
        recipient_email: payload.recipient_email ?? null,
      }),
    }
  );
  if (!res.ok) await throwApiError(res, "Cowork action failed");
  const data = await res.json();
  if (data && data.action) {
    return data as { action: CoworkActionItem; actions?: CoworkActionItem[] };
  }
  return { action: data as CoworkActionItem };
}

export async function fetchCoworkActions(
  sessionId: string
): Promise<{ actions: CoworkActionItem[] }> {
  const res = await apiFetch(
    `${API_BASE}/api/cowork/sessions/${encodeURIComponent(sessionId)}/actions`,
    { cache: "no-store" }
  );
  if (!res.ok) {
    if (res.status === 404) return { actions: [] };
    await throwApiError(res, "Failed to load Cowork actions");
  }
  const data = await res.json();
  if (Array.isArray(data)) {
    return { actions: data as CoworkActionItem[] };
  }
  return { actions: Array.isArray(data?.actions) ? (data.actions as CoworkActionItem[]) : [] };
}

export interface VaultDocItem {
  filename: string;
  title: string;
  category: string;
  size_bytes: number;
  preview: string;
}

export interface CoworkVoiceCommandResponse {
  transcript: string;
  command: string;
  matched_docs: Array<{ filename: string; title: string; category: string; score: number }>;
  shared_rag_docs: SessionDocumentItem[];
  action: CoworkActionItem;
  buyer_notified: boolean;
}

export async function fetchCoworkVaultDocs(): Promise<{ docs: VaultDocItem[] }> {
  const res = await apiFetch(`${API_BASE}/api/cowork/vault/docs`, { cache: "no-store" });
  if (!res.ok) {
    if (res.status === 404) return { docs: [] };
    await throwApiError(res, "Failed to load Cowork vault documents");
  }
  const data = await res.json();
  return { docs: Array.isArray(data?.docs) ? (data.docs as VaultDocItem[]) : [] };
}

export async function sendCoworkVoiceCommand(
  sessionId: string,
  opts: {
    transcript?: string;
    audioBlob?: Blob;
    filename?: string;
    channel?: "auto" | "email" | "whatsapp" | "calendar";
    recipient_email?: string | null;
  }
): Promise<CoworkVoiceCommandResponse> {
  const form = new FormData();
  if (opts.transcript) form.append("transcript", opts.transcript);
  if (opts.filename) form.append("filename", opts.filename);
  form.append("channel", opts.channel ?? "auto");
  if (opts.recipient_email) form.append("recipient_email", opts.recipient_email);
  if (opts.audioBlob) {
    const mime = (opts.audioBlob.type || "").toLowerCase();
    const ext = mime.includes("mp4") ? "mp4" : mime.includes("ogg") ? "ogg" : mime.includes("wav") ? "wav" : "webm";
    form.append("audio_file", opts.audioBlob, `cowork.${ext}`);
  }
  const res = await apiFetch(
    `${API_BASE}/api/cowork/sessions/${encodeURIComponent(sessionId)}/voice-command`,
    {
      method: "POST",
      body: form,
    }
  );
  if (!res.ok) await throwApiError(res, "Cowork voice command failed");
  return res.json();
}

export async function callCoworkMcpTool(
  toolName:
    | "get_skill_mastery"
    | "get_latest_debrief"
    | "get_followup_recap"
    | "recommend_next_drill",
  args: Record<string, unknown> = {}
): Promise<{
  jsonrpc: string;
  id?: string | number;
  result?: {
    content?: Array<{ type: string; text: string }>;
    structuredContent?: Record<string, unknown>;
  };
  error?: { code: number; message: string };
}> {
  const res = await apiFetch(`${API_BASE}/api/cowork/mcp`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: Date.now(),
      method: "tools/call",
      params: { name: toolName, arguments: args },
    }),
  });
  if (!res.ok) await throwApiError(res, "Cowork MCP call failed");
  return res.json();
}
