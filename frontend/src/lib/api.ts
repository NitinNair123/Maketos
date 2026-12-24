export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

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
  | "punjabi";

export interface SupportedLanguageOption {
  code: LanguageKey;
  label: string;
  native_label: string;
  bcp47: string;
  stt_mode: string;
  featured: boolean;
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

export interface SystemStatus {
  learner: {
    id: string;
    display_name: string;
    mode: string;
    voice_recording_consent: boolean;
  };
  providers_configured: {
    sarvam_voice: boolean;
    sarvam_llm?: boolean;
    elevenlabs_voice: boolean;
    gemini_llm: boolean;
    groq_llm_and_whisper: boolean;
    default_voice_strategy: string;
    llm_primary_provider?: string;
  };
  sarvam_models?: {
    llm: string;
    stt: string;
    tts: string;
    tts_beta_active?: boolean;
    translate: string;
  };
  supported_languages?: SupportedLanguageOption[];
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
}

export interface SessionStateResponse {
  session_id: string;
  status: string;
  final_outcome: string;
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
  live_mood_indicator: string;
  turns: SessionTurnRecord[];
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

export async function fetchSystemStatus(): Promise<SystemStatus> {
  const res = await fetch(`${API_BASE}/api/system/status`, { cache: "no-store" });
  if (!res.ok) throw new Error(await extractApiError(res, "Failed to load system status"));
  return res.json();
}

export async function updateConsent(consent: boolean): Promise<void> {
  const res = await fetch(`${API_BASE}/api/system/consent`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ voice_recording_consent: consent }),
  });
  if (!res.ok) throw new Error(await extractApiError(res, "Failed to save consent preference"));
}

export async function fetchProducts(): Promise<ProductPlaybook[]> {
  const res = await fetch(`${API_BASE}/api/products`, { cache: "no-store" });
  if (!res.ok) throw new Error(await extractApiError(res, "Failed to load products"));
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
  const res = await fetch(`${API_BASE}/api/products`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await extractApiError(res, "Failed to create custom product"));
  return res.json();
}

export async function generateOnboardingQuestions(payload: {
  name: string;
  selling_price: number;
  short_description: string;
  category: string;
}): Promise<OnboardingQuestionsResponse> {
  const res = await fetch(`${API_BASE}/api/products/onboarding/questions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await extractApiError(res, "Failed to generate tailored questions"));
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
  const res = await fetch(`${API_BASE}/api/products/onboarding/finalize`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await extractApiError(res, "Failed to finalize product playbook"));
  return res.json();
}

const inFlightEndRequests = new Map<string, Promise<void>>();
const inFlightDebriefRequests = new Map<string, Promise<unknown>>();
const inFlightSessionRequests = new Map<string, Promise<SessionStateResponse>>();

export async function fetchSessionState(sessionId: string): Promise<SessionStateResponse> {
  const existing = inFlightSessionRequests.get(sessionId);
  if (existing) return existing;

  const promise = (async () => {
    const res = await fetch(`${API_BASE}/api/sessions/${sessionId}`, { cache: "no-store" });
    if (!res.ok) throw new Error(await extractApiError(res, "Failed to load session"));
    return (await res.json()) as SessionStateResponse;
  })().finally(() => {
    inFlightSessionRequests.delete(sessionId);
  });

  inFlightSessionRequests.set(sessionId, promise);
  return promise;
}

export async function endSession(sessionId: string): Promise<void> {
  const existing = inFlightEndRequests.get(sessionId);
  if (existing) return existing;

  const promise = (async () => {
    const res = await fetch(`${API_BASE}/api/sessions/${sessionId}/end`, { method: "POST" });
    if (!res.ok) throw new Error(await extractApiError(res, "Failed to end session"));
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
    const res = await fetch(`${API_BASE}/api/sessions/${sessionId}/debrief`, { cache: "no-store" });
    if (!res.ok) {
      const msg = await extractApiError(res, "Could not load debrief");
      const err = new Error(msg) as Error & { status?: number };
      err.status = res.status;
      throw err;
    }
    return (await res.json()) as T;
  })().finally(() => {
    inFlightDebriefRequests.delete(sessionId);
  });

  inFlightDebriefRequests.set(sessionId, promise);
  return promise;
}

export async function createFollowUpSession(
  sessionId: string,
  payload: { days_elapsed: number; voice_strategy?: string | null }
): Promise<FollowUpSessionResponse> {
  const res = await fetch(`${API_BASE}/api/sessions/${sessionId}/followup`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await extractApiError(res, "Failed to launch follow-up call"));
  return res.json();
}

export async function createBranchSession(
  sessionId: string,
  payload: { branch_from_turn_index: number; voice_strategy?: string | null }
): Promise<BranchSessionResponse> {
  const res = await fetch(`${API_BASE}/api/sessions/${sessionId}/branch`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await extractApiError(res, "Failed to create practice branch"));
  return res.json();
}

export async function speculateTurn(
  sessionId: string,
  payload: {
    utterance_id: string;
    partial_transcript: string;
    is_micro_pause: boolean;
  }
): Promise<void> {
  try {
    const form = new FormData();
    form.append("utterance_id", payload.utterance_id);
    form.append("partial_transcript", payload.partial_transcript);
    form.append("is_micro_pause", payload.is_micro_pause ? "true" : "false");
    await fetch(`${API_BASE}/api/sessions/${sessionId}/turn/speculate`, {
      method: "POST",
      body: form,
    });
  } catch {
    // Speculative pre-warming is best-effort; never interrupt user speech on failure
  }
}

export async function deleteSession(sessionId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/sessions/${sessionId}`, { method: "DELETE" });
  if (!res.ok) throw new Error(await extractApiError(res, "Failed to delete session"));
}

export async function translateDebrief(
  sessionId: string,
  targetLanguageCode: string
): Promise<TranslatedDebriefResponse> {
  const res = await fetch(`${API_BASE}/api/sessions/${sessionId}/debrief/translate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target_language_code: targetLanguageCode }),
  });
  if (!res.ok) throw new Error(await extractApiError(res, "Failed to translate coaching report"));
  return res.json();
}
