"use client";

import { use, useCallback, useEffect, useId, useRef, useState } from "react";
import { CallReward, type Receipt } from "@/components/Rewards";
import { Fluency, type FluencyReport } from "@/components/Fluency";
import { ProviderModeBadge } from "@/components/ProviderModeBadge";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  API_BASE,
  CoworkActionItem,
  DictatedNote,
  FollowUpArtifacts,
  LanguageKey,
  MethodologyScorecard,
  PersonaSelfMemory,
  RagAuditSummary,
  SarvamStackBadge,
  SessionStateResponse,
  TranslatedDebriefResponse,
  VoiceAgentHandoff,
  apiFetch,
  createBranchSession,
  createFollowUpSession,
  deleteSession,
  dictateDebriefNote,
  executeCoworkAction,
  extractApiError,
  fetchCoworkActions,
  fetchDebriefReport,
  fetchSamvaadBlueprint,
  fetchSessionState,
  requestVoiceCoachBriefing,
  testSamvaadCoachTool,
  translateDebrief,
} from "@/lib/api";
import { DebriefIntegrationsCard } from "@/components/DebriefIntegrationsCard";
import { AnimatedScoreRing } from "@/components/AnimatedScoreRing";
import { Hero3DOrb } from "@/components/Hero3DOrb";

const TRANSLATE_LANGUAGES = [
  { code: "hi-IN", label: "Hindi (हिन्दी)" },
  { code: "ta-IN", label: "Tamil (தமிழ்)" },
  { code: "te-IN", label: "Telugu (తెలుగు)" },
  { code: "kn-IN", label: "Kannada (ಕನ್ನಡ)" },
  { code: "bn-IN", label: "Bengali (বাংলা)" },
  { code: "mr-IN", label: "Marathi (मराठी)" },
  { code: "gu-IN", label: "Gujarati (ગુજરાતી)" },
  { code: "ml-IN", label: "Malayalam (മലയാളം)" },
  { code: "pa-IN", label: "Punjabi (ਪੰਜਾਬੀ)" },
  { code: "od-IN", label: "Odia (ଓଡ଼ିଆ)" },
];

interface TrajectoryPoint {
  turn_index: number;
  speaker: string;
  trust_score: number;
  patience_score: number;
  perceived_value_score: number;
  reservation_price: number;
}

interface DebriefData {
  reward?: Receipt;
  combined_score?: number;
  delivery?: FluencyReport & {
    detector?:string; confidence_method?:string; reason?:string;
    observations?: {speech_seconds:number; coverage:string; endings_measured:number;
      highlights: {kind:string; at:number; seconds?:number; db?:number}[];
      student_model?: {
        model: string;
        windows: number;
        mean_gap_risk: number;
        max_gap_risk: number;
        max_gap_at_s?: number | null;
        mean_fade_risk: number;
        max_fade_risk: number;
        max_fade_at_s?: number | null;
        vocal_variation_index?: number;
        acted_reference_only?: boolean;
      }};
    sections?: {relative_level_db?:number; student_gap_risk?:number; student_fade_risk?:number; tone?:string; tone_cue?:string; coverage?:string; fillers?:number; repetitions?:number; restarts?:number; ending_drop_db?:number | null; endings_measured?:number; confidence?:number; modulation?:number; tip?:string; start_s?:number; end_s?:number; level_span_db?:number; pitch_span_semitones?:number; pause_fraction_percent?:number}[];
    status:string; score?:number; confidence?:number; modulation?:number;
    seconds?:number; evidence?:string; exercise?:string;
  };
  outcome: string;
  coaching_flags: string[];
  what_went_well: { turn_index: number; quote: string; insight: string }[];
  mistakes_and_missed_opportunities: {
    turn_index: number;
    quote: string;
    what_went_wrong?: string;
    insight?: string;
  }[];
  what_to_say_instead: {
    turn_index: number;
    original_quote: string;
    better_response: string;
    why_it_works: string;
  }[];
  earned_achievements: { id: string; title: string; reason: string }[];
  methodology_scorecard?: MethodologyScorecard;
  followup_artifacts?: FollowUpArtifacts;
  sarvam_stack_used?: SarvamStackBadge[];
  voice_agent_handoff?: VoiceAgentHandoff;
  dictated_notes?: DictatedNote[];
  behind_the_curtain: {
    customer_archetype_revealed: string;
    convertibility_truth: string;
    unconvertible_reason: string | null;
    budget_reality_vs_claim: {
      product_list_price: number;
      what_customer_claimed_budget: number | null;
      initial_expected_price: number;
      initial_reservation_price: number;
      final_reservation_price: number;
      actual_hard_budget_cap: number;
      lowest_price_you_offered: number | null;
    };
    competitor_bluff_vs_truth: {
      competitor_name: string | null;
      claimed_competitor_price: number | null;
      actual_competitor_price: number | null;
      was_bluffing_lower: boolean;
      competitor_mentioned_on_call?: boolean;
    };
    decision_authority_truth: {
      authority_type: string;
      final_decision_maker: string;
      approval_truly_required: boolean;
      was_using_stakeholder_as_fake_excuse: boolean;
      stakeholder_mentioned_on_call?: boolean;
    };
    misconceptions_audit: {
      initial_misconceptions: string[];
      still_unresolved: string[];
      resolved_by_you: string[];
    };
    persona_self_memory?: PersonaSelfMemory;
    turn_by_turn_trajectory?: TrajectoryPoint[];
    rag_audit?: RagAuditSummary;
  };
}

function outcomeBadgeClass(outcome: string): string {
  if (outcome === "purchased") return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
  if (outcome === "disqualified_cleanly") return "border-sky-500/40 bg-sky-500/15 text-sky-300";
  if (outcome === "hung_up") return "border-rose-500/40 bg-rose-500/15 text-rose-300";
  return "border-amber-500/40 bg-amber-500/15 text-amber-300";
}

function buildPolylinePoints(
  points: TrajectoryPoint[],
  accessor: (p: TrajectoryPoint) => number,
  width: number,
  height: number,
  padX: number,
  padY: number
): string {
  if (points.length === 0) return "";
  const usableW = width - padX * 2;
  const usableH = height - padY * 2;
  return points
    .map((pt, idx) => {
      const x =
        points.length === 1
          ? padX + usableW / 2
          : padX + (idx / (points.length - 1)) * usableW;
      const clamped = Math.max(0, Math.min(100, accessor(pt)));
      const y = padY + usableH - (clamped / 100) * usableH;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

function TrajectoryChart({ points }: { points: TrajectoryPoint[] }) {
  // Keep one point per customer response (plus turn 0) to avoid duplicate paired snapshots
  const customerPoints = points.filter((p) => p.speaker === "customer");
  const series = customerPoints.length > 0 ? customerPoints : points;
  if (series.length === 0) return null;

  const width = 560;
  const height = 170;
  const padX = 28;
  const padY = 18;
  const usableW = width - padX * 2;
  const usableH = height - padY * 2;

  const trustLine = buildPolylinePoints(series, (p) => p.trust_score, width, height, padX, padY);
  const patienceLine = buildPolylinePoints(series, (p) => p.patience_score, width, height, padX, padY);
  const valueLine = buildPolylinePoints(series, (p) => p.perceived_value_score, width, height, padX, padY);

  const first = series[0];
  const last = series[series.length - 1];
  const resDelta = Math.round(last.reservation_price - first.reservation_price);

  return (
    <div className="space-y-4">
      {/* Legend + Delta summary */}
      <div className="flex flex-wrap items-center justify-between gap-3 text-[11px]">
        <div className="flex flex-wrap items-center gap-3.5 text-zinc-300">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-emerald-400" />
            Trust ({Math.round(first.trust_score)} → {Math.round(last.trust_score)})
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-amber-400" />
            Patience ({Math.round(first.patience_score)} → {Math.round(last.patience_score)})
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-sky-300" />
            Perceived Value ({Math.round(first.perceived_value_score)} → {Math.round(last.perceived_value_score)})
          </span>
        </div>
        <span
          className={`rounded-lg border px-2.5 py-1 font-mono text-[11px] font-medium ${
            resDelta >= 0
              ? "border-emerald-500/25 bg-emerald-500/10 text-emerald-300"
              : "border-rose-500/25 bg-rose-500/10 text-rose-300"
          }`}
        >
          Willingness to Pay: ₹{Math.round(first.reservation_price).toLocaleString("en-IN")} → ₹
          {Math.round(last.reservation_price).toLocaleString("en-IN")} (
          {resDelta >= 0 ? "+" : "-"}₹{Math.abs(resDelta).toLocaleString("en-IN")})
        </span>
      </div>

      {/* Responsive SVG Line Chart */}
      <div className="surface-recessed overflow-x-auto rounded-2xl p-3">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label="Turn-by-turn customer trust, patience, and perceived value trajectory"
          className="h-44 w-full min-w-[320px]"
        >
          {[0, 25, 50, 75, 100].map((tick) => {
            const y = padY + usableH - (tick / 100) * usableH;
            return (
              <g key={tick}>
                <line
                  x1={padX}
                  y1={y}
                  x2={width - padX}
                  y2={y}
                  stroke="rgba(148,163,184,0.12)"
                  strokeDasharray={tick === 50 ? "3 3" : undefined}
                />
                <text
                  x={padX - 6}
                  y={y + 3}
                  textAnchor="end"
                  fill="#94a3b8"
                  fontSize="9.5"
                  fontFamily="monospace"
                >
                  {tick}
                </text>
              </g>
            );
          })}

          {series.length > 1 && (
            <>
              <polyline fill="none" stroke="#34d399" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" points={trustLine} />
              <polyline fill="none" stroke="#fbbf24" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" points={patienceLine} />
              <polyline fill="none" stroke="#a78bfa" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" points={valueLine} />
            </>
          )}

          {series.map((pt, idx) => {
            const x =
              series.length === 1
                ? padX + usableW / 2
                : padX + (idx / (series.length - 1)) * usableW;
            const yTrust = padY + usableH - (Math.max(0, Math.min(100, pt.trust_score)) / 100) * usableH;
            const yPat = padY + usableH - (Math.max(0, Math.min(100, pt.patience_score)) / 100) * usableH;
            const yVal = padY + usableH - (Math.max(0, Math.min(100, pt.perceived_value_score)) / 100) * usableH;
            return (
              <g key={pt.turn_index}>
                <circle cx={x} cy={yTrust} r="3" fill="#34d399" />
                <circle cx={x} cy={yPat} r="3" fill="#fbbf24" />
                <circle cx={x} cy={yVal} r="3" fill="#a78bfa" />
                <text
                  x={x}
                  y={height - 3}
                  textAnchor="middle"
                  fill="#71717a"
                  fontSize="9"
                  fontFamily="monospace"
                >
                  T{pt.turn_index}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
}

export default function DebriefPage({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = use(params);
  const router = useRouter();
  const deleteDialogRef = useRef<HTMLDialogElement>(null);
  const deletingRef = useRef<boolean>(false);
  const deleteTitleId = useId();
  const truthCaptionId = useId();

  const [report, setReport] = useState<DebriefData | null>(null);
  const [sessionDetails, setSessionDetails] = useState<SessionStateResponse | null>(null);
  const [showTranscript, setShowTranscript] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [isActiveSessionError, setIsActiveSessionError] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [deleting, setDeleting] = useState<boolean>(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [launchingFollowUp, setLaunchingFollowUp] = useState<boolean>(false);
  const [launchingDrill, setLaunchingDrill] = useState<boolean>(false);
  const [branchingTurn, setBranchingTurn] = useState<number | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [recapTab, setRecapTab] = useState<"whatsapp" | "email">("whatsapp");
  const [copiedRecap, setCopiedRecap] = useState<boolean>(false);
  const [translateLang, setTranslateLang] = useState<string>("hi-IN");
  const [translating, setTranslating] = useState<boolean>(false);
  const [translatedDebrief, setTranslatedDebrief] = useState<TranslatedDebriefResponse | null>(null);
  const [showTranslated, setShowTranslated] = useState<boolean>(false);
  const [dictateLang, setDictateLang] = useState<string>("auto");
  const [dictating, setDictating] = useState<boolean>(false);
  const [recordingNote, setRecordingNote] = useState<boolean>(false);
  const [dictateError, setDictateError] = useState<string | null>(null);
  const [showRawDictationId, setShowRawDictationId] = useState<string | null>(null);
  const [copiedNoteId, setCopiedNoteId] = useState<string | null>(null);
  const [practicedFixes, setPracticedFixes] = useState<number[]>([]);
  const [spotlightTurn, setSpotlightTurn] = useState<number | null>(null);
  const [showProvenance, setShowProvenance] = useState<boolean>(false);
  const [samvaadLoading, setSamvaadLoading] = useState<boolean>(false);

  const jumpToTranscriptTurn = useCallback((turnIndex: number) => {
    setShowTranscript(true);
    setSpotlightTurn(turnIndex);
    setTimeout(() => {
      const el = document.getElementById(`debrief-turn-${turnIndex}`);
      el?.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 80);
    setTimeout(() => {
      setSpotlightTurn((curr) => (curr === turnIndex ? null : curr));
    }, 2600);
  }, []);

  const togglePracticedFix = useCallback((idx: number) => {
    setPracticedFixes((prev) =>
      prev.includes(idx) ? prev.filter((item) => item !== idx) : [...prev, idx]
    );
  }, []);

  const speakBetterLine = useCallback(
    (text: string) => {
      if (typeof window === "undefined" || !("speechSynthesis" in window) || !text.trim()) return;
      try {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = sessionDetails?.pinned_voice?.language_code || "en-IN";
        utter.rate = 1.02;
        window.speechSynthesis.speak(utter);
      } catch {
        // ignore speechSynthesis errors
      }
    },
    [sessionDetails?.pinned_voice?.language_code]
  );
  const [samvaadSummary, setSamvaadSummary] = useState<string | null>(null);
  const [samvaadCopied, setSamvaadCopied] = useState<boolean>(false);
  const [coworkLoading, setCoworkLoading] = useState<boolean>(false);
  const [privateCoach, setPrivateCoach] = useState(false);
  const [coachPending, setCoachPending] = useState(false);
  const [coachResult, setCoachResult] = useState("");
  useEffect(() => {
    const cancel = new AbortController();
    apiFetch(API_BASE + "/api/cowork/practice/coach", { signal: cancel.signal })
      .then(r => r.ok ? r.json() : null)
      .then(data => setPrivateCoach(Boolean(data?.enabled)))
      .catch(() => {});
    return () => cancel.abort();
  }, []);
  async function requestCoach() {
    setCoachPending(true);
    setCoachResult("");
    try {
      const res = await apiFetch(API_BASE + "/api/cowork/practice/coach", {method: "POST"});
      if (!res.ok) throw new Error();
      setCoachResult((await res.json()).reply);
    } catch {
      setCoachResult("The coach is unavailable. Try again shortly.");
    } finally {
      setCoachPending(false);
    }
  }
  const [coworkError, setCoworkError] = useState<string | null>(null);
  const [coworkActions, setCoworkActions] = useState<CoworkActionItem[]>([]);
  const [coworkInstruction, setCoworkInstruction] = useState<string>("");
  const [coworkChannel, setCoworkChannel] = useState<"auto" | "email" | "whatsapp" | "calendar">("email");
  const [coworkRecipientEmail, setCoworkRecipientEmail] = useState<string>("");
  const [copiedCoworkActionId, setCopiedCoworkActionId] = useState<string | null>(null);
  const noteRecorderRef = useRef<MediaRecorder | null>(null);

  async function handleExecuteCoworkAction(
    instructionOverride?: string,
    channelOverride?: "auto" | "email" | "whatsapp" | "calendar"
  ) {
    const instr = (instructionOverride ?? coworkInstruction).trim();
    if (!instr || coworkLoading) return;
    setCoworkLoading(true);
    setCoworkError(null);
    try {
      const res = await executeCoworkAction(sessionId, {
        instruction: instr,
        channel: channelOverride ?? coworkChannel,
        recipient_email: coworkRecipientEmail.trim() || null,
      });
      if (Array.isArray(res.actions) && res.actions.length > 0) {
        setCoworkActions(res.actions);
      } else if (res.action?.id) {
        setCoworkActions((prev) => [res.action, ...prev.filter((a) => a.id !== res.action.id)]);
      }
      if (!instructionOverride) setCoworkInstruction("");
      setReport((prev) =>
        prev
          ? {
              ...prev,
              sarvam_stack_used: (prev.sarvam_stack_used || []).map((b) =>
                b.key === "cowork" ? { ...b, active: true } : b
              ),
            }
          : prev
      );
    } catch (err) {
      setCoworkError(err instanceof Error ? err.message : "Could not run Cowork action");
    } finally {
      setCoworkLoading(false);
    }
  }

  async function handlePlaySpokenCoachDebrief() {
    setSamvaadLoading(true);
    try {
      const lang = sessionDetails?.pinned_voice?.language_code || "hi-IN";
      const res = await requestVoiceCoachBriefing({
        language_code: lang,
        silent_dev: sessionDetails?.pinned_voice?.provider === "browser_fallback",
        session_id: sessionId,
        tts_mode: "fast",
      });
      setSamvaadSummary(res.coach_script);
      setReport((prev) =>
        prev
          ? {
              ...prev,
              sarvam_stack_used: (prev.sarvam_stack_used || []).map((b) =>
                b.key === "voice_agents" ? { ...b, active: true } : b
              ),
            }
          : prev
      );
      if (res.audio_base64 && !res.use_browser_speech_fallback) {
        const audio = new Audio(`data:${res.audio_mime_type || "audio/wav"};base64,${res.audio_base64}`);
        await audio.play().catch(() => {});
      } else if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(res.coach_script);
        utter.lang = lang;
        window.speechSynthesis.speak(utter);
      }
    } catch (err) {
      setSamvaadSummary(err instanceof Error ? err.message : "Could not play spoken coach debrief");
    } finally {
      setSamvaadLoading(false);
    }
  }

  async function handleTestSamvaadTool() {
    setSamvaadLoading(true);
    try {
      const res = await testSamvaadCoachTool("get_latest_debrief");
      setSamvaadSummary(res.speech_summary || res.speech_prompt || "Coach webhook responded OK.");
      setReport((prev) =>
        prev
          ? {
              ...prev,
              sarvam_stack_used: (prev.sarvam_stack_used || []).map((b) =>
                b.key === "voice_agents" ? { ...b, active: true } : b
              ),
            }
          : prev
      );
    } catch (err) {
      setSamvaadSummary(err instanceof Error ? err.message : "Could not call Samvaad webhook");
    } finally {
      setSamvaadLoading(false);
    }
  }

  async function handleCopySamvaadBlueprint() {
    setSamvaadLoading(true);
    try {
      const bp = await fetchSamvaadBlueprint("hi-IN");
      await navigator.clipboard.writeText(JSON.stringify(bp.blueprint, null, 2));
      setSamvaadCopied(true);
      setTimeout(() => setSamvaadCopied(false), 1800);
    } catch (err) {
      setSamvaadSummary(err instanceof Error ? err.message : "Could not fetch Samvaad blueprint");
    } finally {
      setSamvaadLoading(false);
    }
  }
  const noteChunksRef = useRef<Blob[]>([]);
  const actionLockRef = useRef<boolean>(false);
  const mountedRef = useRef<boolean>(true);
  const loadReqRef = useRef<number>(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (noteRecorderRef.current && noteRecorderRef.current.state !== "inactive") {
        noteRecorderRef.current.stop();
      }
    };
  }, []);

  async function submitDictatedAudio(blobOrFile: Blob | File) {
    setDictating(true);
    setDictateError(null);
    try {
      const res = await dictateDebriefNote(sessionId, blobOrFile, dictateLang);
      setReport((prev) =>
        prev
          ? {
              ...prev,
              dictated_notes: res.dictated_notes,
              sarvam_stack_used: (prev.sarvam_stack_used || []).map((b) =>
                b.key === "dictate" ? { ...b, active: res.note.provider === "sarvam_dictate" || b.active } : b
              ),
            }
          : prev
      );
    } catch (err) {
      setDictateError(err instanceof Error ? err.message : "Could not transcribe voice note");
    } finally {
      setDictating(false);
    }
  }

  async function toggleRecordDictatedNote() {
    if (recordingNote && noteRecorderRef.current) {
      noteRecorderRef.current.stop();
      setRecordingNote(false);
      return;
    }
    setDictateError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      noteChunksRef.current = [];
      rec.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) noteChunksRef.current.push(ev.data);
      };
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(noteChunksRef.current, { type: rec.mimeType || "audio/webm" });
        if (blob.size > 0) void submitDictatedAudio(blob);
      };
      noteRecorderRef.current = rec;
      rec.start();
      setRecordingNote(true);
    } catch (err) {
      setDictateError(err instanceof Error ? err.message : "Microphone access denied");
    }
  }

  async function handleTranslateDebrief() {
    if (translating) return;
    setTranslating(true);
    setActionError(null);
    try {
      const res = await translateDebrief(sessionId, translateLang);
      setTranslatedDebrief(res);
      setShowTranslated(true);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not translate debrief");
    } finally {
      setTranslating(false);
    }
  }

  const loadDebrief = useCallback(async () => {
    const reqId = ++loadReqRef.current;
    const isStale = () => !mountedRef.current || reqId !== loadReqRef.current;
    setLoading(true);
    setError(null);
    setIsActiveSessionError(false);
    try {
      const [data, sessionState, actionsRes] = await Promise.all([
        fetchDebriefReport<DebriefData>(sessionId),
        fetchSessionState(sessionId).catch(() => null),
        fetchCoworkActions(sessionId).catch(() => ({ actions: [] })),
      ]);
      if (isStale()) return;
      setReport(data);
      if (sessionState) setSessionDetails(sessionState);
      if (Array.isArray(actionsRes?.actions)) setCoworkActions(actionsRes.actions);
    } catch (e) {
      if (isStale()) return;
      const status = (e as { status?: number })?.status;
      if (status === 401) {
        router.replace("/login");
        return;
      }
      if (status === 409) setIsActiveSessionError(true);
      setError(e instanceof Error ? e.message : "Failed to load debrief");
    } finally {
      if (!isStale()) setLoading(false);
    }
  }, [router, sessionId]);

  useEffect(() => {
    void loadDebrief();
  }, [loadDebrief]);

  async function handleConfirmDelete() {
    if (deletingRef.current) return;
    deletingRef.current = true;
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteSession(sessionId);
      if (deleteDialogRef.current) {
        deleteDialogRef.current.returnValue = "";
        deleteDialogRef.current.close();
      }
      router.push("/");
    } catch (err) {
      setDeleteError(
        err instanceof Error
          ? err.message
          : "Could not delete session from local database. Please retry."
      );
      deletingRef.current = false;
      setDeleting(false);
    }
  }

  function resolveSafeVoiceStrategy(): string | null {
    // Strictly preserve 0-credit Browser mode when parent session used browser fallback (or state unavailable)
    if (!sessionDetails || sessionDetails.pinned_voice?.provider === "browser_fallback") {
      return "silent_dev";
    }
    return null;
  }

  async function handleStartFollowUp() {
    if (actionLockRef.current) return;
    actionLockRef.current = true;
    setLaunchingFollowUp(true);
    setActionError(null);
    try {
      const followUp = await createFollowUpSession(sessionId, {
        days_elapsed: 3,
        voice_strategy: resolveSafeVoiceStrategy(),
      });
      try {
        sessionStorage.setItem(`session_boot_${followUp.session_id}`, JSON.stringify(followUp));
      } catch {
        // Ignore storage quota errors; call page hydrates from GET /api/sessions/{id}
      }
      router.push(`/call/${followUp.session_id}`);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Could not launch follow-up call. Please retry."
      );
      actionLockRef.current = false;
      setLaunchingFollowUp(false);
    }
  }

  async function handleStartRecommendedDrill() {
    if (actionLockRef.current || !report?.followup_artifacts?.recommended_drill) return;
    const drill = report.followup_artifacts.recommended_drill;
    const productId = sessionDetails?.product?.id;
    if (!productId) {
      router.push(
        `/?drill_archetype=${encodeURIComponent(drill.archetype_override)}&drill_difficulty=${encodeURIComponent(
          drill.difficulty
        )}`
      );
      return;
    }

    actionLockRef.current = true;
    setLaunchingDrill(true);
    setActionError(null);
    try {
      const lang = (sessionDetails?.lead_card?.preferred_language as LanguageKey) || "hinglish";
      const res = await apiFetch(`${API_BASE}/api/sessions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          product_id: productId,
          difficulty: drill.difficulty,
          language_style: lang,
          lead_info_level: "basic",
          voice_strategy: resolveSafeVoiceStrategy() ?? "silent_dev",
          tts_mode: "fast",
          archetype_override: drill.archetype_override,
        }),
      });
      if (res.status === 401) {
        router.replace("/login");
        return;
      }
      if (!res.ok) {
        throw new Error(await extractApiError(res, "Could not launch recommended drill"));
      }
      const data = await res.json();
      try {
        sessionStorage.setItem(`session_boot_${data.session_id}`, JSON.stringify(data));
      } catch {
        // Ignore storage quota errors
      }
      router.push(`/call/${data.session_id}`);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Could not launch recommended drill. Please retry."
      );
      actionLockRef.current = false;
      setLaunchingDrill(false);
    }
  }

  async function handleCopyRecap(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedRecap(true);
      window.setTimeout(() => setCopiedRecap(false), 2000);
    } catch {
      setActionError("Clipboard copy blocked by browser — select and copy text manually.");
    }
  }

  async function handleRetryBranch(turnIndex: number) {
    if (actionLockRef.current) return;
    actionLockRef.current = true;
    setBranchingTurn(turnIndex);
    setActionError(null);
    try {
      const branch = await createBranchSession(sessionId, {
        branch_from_turn_index: turnIndex,
        voice_strategy: resolveSafeVoiceStrategy(),
      });
      try {
        sessionStorage.setItem(`session_boot_${branch.session_id}`, JSON.stringify(branch));
      } catch {
        // Ignore storage quota errors; call page hydrates from GET /api/sessions/{id}
      }
      router.push(`/call/${branch.session_id}`);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Could not create practice branch. Please retry."
      );
      actionLockRef.current = false;
      setBranchingTurn(null);
    }
  }

  if (error) {
    return (
      <main className="mx-auto flex min-h-screen max-w-lg flex-col items-center justify-center p-8 text-center">
        <p role="alert" className="text-sm text-rose-300">
          {error}
        </p>
        <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
          {isActiveSessionError && (
            <Link
              href={`/call/${sessionId}`}
              className="rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-emerald-500"
            >
              Return to Active Call
            </Link>
          )}
          <button
            type="button"
            onClick={() => void loadDebrief()}
            className="rounded-xl border border-sky-200/[0.24] bg-white/[0.05] px-4 py-2 text-xs font-semibold text-zinc-200 transition hover:bg-white/[0.1]"
          >
            Retry
          </button>
          <Link
            href="/"
            className="rounded-xl bg-sky-500 px-4 py-2 text-xs font-semibold text-white transition hover:bg-sky-400"
          >
            Return Home
          </Link>
        </div>
      </main>
    );
  }

  if (loading || !report) {
    return (
      <main className="mx-auto max-w-5xl space-y-6 px-5 pt-10 pb-16" aria-busy="true" aria-label="Loading coaching debrief">
        <div className="flex items-center justify-between">
          <div className="h-5 w-44 animate-pulse rounded-lg bg-white/[0.08]" />
          <div className="h-9 w-32 animate-pulse rounded-xl bg-white/[0.08]" />
        </div>
        <div className="h-28 animate-pulse rounded-3xl border border-sky-200/[0.15] bg-white/[0.04]" />
        <div className="grid gap-4 sm:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-2xl border border-sky-200/[0.15] bg-white/[0.04]" />
          ))}
        </div>
        <div className="h-56 animate-pulse rounded-3xl border border-sky-200/[0.15] bg-white/[0.04]" />
        <p className="text-center text-xs text-slate-400">Analyzing conversation against hidden customer psychology...</p>
      </main>
    );
  }

  const btc = report.behind_the_curtain;
  const bud = btc.budget_reality_vs_claim;
  const comp = btc.competitor_bluff_vs_truth;
  const auth = btc.decision_authority_truth;
  const misc = btc.misconceptions_audit;
  const selfMemory = btc.persona_self_memory;
  const trajectory = btc.turn_by_turn_trajectory || [];
  const prospectName = sessionDetails?.lead_card?.full_name || "Prospect";
  const prospectFirstName = prospectName.split(" ")[0];

  return (
    <div className="min-h-screen pb-28 sm:pb-24">
      {/* Top Bar */}
      <nav className="sticky top-0 z-20 border-b border-sky-200/15 bg-[#060d1a]/82 backdrop-blur-xl">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-5 py-3.5">
          <Link href="/" className="text-sm font-bold tracking-tight text-white">
            PitchCraft <span className="font-normal text-slate-400">/ Debrief</span>
          </Link>
          <div className="flex flex-wrap items-center gap-2.5">
            <ProviderModeBadge
              modeInfo={sessionDetails?.provider_mode_info || null}
              variant="compact"
            />
            <button
              type="button"
              onClick={() => {
                setDeleteError(null);
                deleteDialogRef.current?.showModal();
              }}
              className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2 text-xs font-medium text-rose-300 transition hover:bg-rose-500/20"
            >
              Delete Session
            </button>
            <Link
              href="/"
              className="rounded-xl bg-gradient-to-r from-sky-400 to-blue-500 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-violet-950/40 transition hover:brightness-110"
            >
              Next Customer →
            </Link>
          </div>
        </div>
      </nav>

      <main className="mx-auto max-w-5xl space-y-7 px-5 pt-8">
        {/* Outcome Hero */}
        <header className="workspace-intro surface-card animate-fade-up rounded-3xl p-6">
          <div className="flex flex-wrap items-center gap-2.5">
            <span
              className={`rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-wide ${outcomeBadgeClass(
                report.outcome
              )}`}
            >
              {report.outcome.replace(/_/g, " ")}
            </span>
            <span className="rounded-full border border-sky-200/[0.18] bg-white/[0.04] px-3 py-1 text-xs text-zinc-300">
              Archetype: <strong className="text-white">{btc.customer_archetype_revealed}</strong>
            </span>
            <span className="rounded-full border border-sky-200/[0.18] bg-white/[0.04] px-3 py-1 text-xs capitalize text-zinc-400">
              {btc.convertibility_truth.replace(/_/g, " ")}
            </span>
            {sessionDetails?.product?.name && (
              <span className="rounded-full border border-sky-200/[0.18] bg-white/[0.04] px-3 py-1 text-xs text-zinc-400">
                {sessionDetails.product.name}
              </span>
            )}
            {sessionDetails?.is_practice_branch && (
              <span className="rounded-full border border-sky-500/35 bg-sky-500/15 px-3 py-1 text-xs font-medium text-sky-300">
                Practice Branch · Turn #{sessionDetails.branch_from_turn_index ?? 0}
              </span>
            )}
            {(sessionDetails?.call_number ?? 1) > 1 && !sessionDetails?.is_practice_branch && (
              <span className="rounded-full border border-sky-500/35 bg-sky-500/15 px-3 py-1 text-xs font-medium text-sky-300">
                Follow-Up Call #{sessionDetails?.call_number}
              </span>
            )}
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-4">
            <h1 className="text-2xl font-bold tracking-tight text-white sm:text-3xl">
              Behind the Curtain &amp; Coaching Debrief
            </h1>
            <div className="flex flex-wrap items-center gap-2">
              {sessionDetails?.is_practice_branch && sessionDetails.parent_session_id && (
                <Link
                  href={`/debrief/${sessionDetails.parent_session_id}`}
                  className="rounded-xl border border-sky-200/[0.22] bg-white/[0.04] px-3.5 py-2 text-xs font-medium text-zinc-200 transition hover:bg-white/[0.08]"
                >
                  Original Debrief
                </Link>
              )}
              <button
                type="button"
                disabled={launchingFollowUp || branchingTurn !== null}
                onClick={handleStartFollowUp}
                className="inline-flex items-center gap-2 rounded-xl border border-sky-500/40 bg-sky-500/15 px-4 py-2 text-xs font-semibold text-sky-100 transition hover:bg-sky-500/25 active:scale-[0.98] disabled:opacity-50"
              >
                {launchingFollowUp ? (
                  <>
                    <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-sky-200/30 border-t-sky-200" />
                    Dialing Follow-Up...
                  </>
                ) : (
                  "Follow-Up Call (3 Days Later)"
                )}
              </button>
            </div>
          </div>
          {actionError && (
            <div
              role="alert"
              className="mt-3 flex items-center justify-between gap-3 rounded-xl border border-rose-500/35 bg-rose-500/15 px-3.5 py-2.5 text-xs text-rose-200"
            >
              <span>{actionError}</span>
              <button
                type="button"
                onClick={() => setActionError(null)}
                className="shrink-0 text-rose-300 hover:text-white"
              >
                Dismiss
              </button>
            </div>
          )}
          {report.coaching_flags && report.coaching_flags.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {report.coaching_flags.map((flag) => (
                <span
                  key={flag}
                  className="rounded-md border border-sky-300/25 bg-sky-400/10 px-2 py-0.5 font-mono text-[10px] text-sky-100"
                >
                  {flag.replace(/_/g, " ")}
                </span>
              ))}
            </div>
          )}
          {btc.unconvertible_reason && (
            <p className="mt-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
              <strong>Unconvertible Lead Truth:</strong> {btc.unconvertible_reason}
            </p>
          )}
          {/* Sarvam Mayura Native-Language Coaching Translator */}
          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-sky-200/[0.15] pt-4">
            <span className="text-[11px] font-medium text-zinc-400">
              Study coaching in your language (Sarvam Mayura):
            </span>
            <select
              aria-label="Select debrief translation language"
              value={translateLang}
              onChange={(e) => setTranslateLang(e.target.value)}
              className="input-field rounded-lg px-2.5 py-1.5 text-xs"
            >
              {TRANSLATE_LANGUAGES.map((tl) => (
                <option key={tl.code} value={tl.code}>
                  {tl.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={translating}
              onClick={() => void handleTranslateDebrief()}
              className="rounded-lg border border-sky-300/40 bg-sky-400/15 px-3 py-1.5 text-xs font-semibold text-sky-100 transition hover:bg-sky-400/25 disabled:opacity-40"
            >
              {translating ? "Translating..." : "Translate"}
            </button>
            {translatedDebrief && (
              <button
                type="button"
                onClick={() => setShowTranslated((v) => !v)}
                className="rounded-lg border border-sky-200/[0.22] bg-white/[0.05] px-2.5 py-1.5 text-xs font-medium text-zinc-300 transition hover:bg-white/[0.1]"
              >
                {showTranslated ? "Show Original" : "Show Translated"}
              </button>
            )}
          </div>
        </header>
        {report.reward && <CallReward receipt={report.reward} />}
        {report.delivery && <section className="glass-panel animate-fade-up rounded-3xl p-5 sm:p-6">
          <h2 className="text-xl font-semibold">Voice delivery</h2>
          {report.delivery.status === "local_only" && report.delivery.observations ? <div className="mt-3 text-sm text-slate-300">
            <p>Gemini review was unavailable. Your sales score is unchanged.</p>
            <p className="mt-2">Local measurements · {report.delivery.observations.speech_seconds}s of speech · {report.delivery.observations.endings_measured} measurable endings.</p>
            {report.delivery.observations.highlights.map(h=><p key={h.kind}>At {h.at}s · {h.kind === "pause" ? `${h.seconds}s pause` : `Ending softened by ${h.db} dB`}</p>)}
            {report.delivery.observations.student_model && (
              <div className="mt-3 rounded-2xl border border-sky-300/20 bg-sky-400/5 p-3 text-xs text-slate-200">
                <div className="font-semibold text-sky-200">10-Language Neural Acoustic Check (ONNX CPU)</div>
                <p className="mt-1 text-slate-300">
                  {report.delivery.observations.student_model.windows} single-turn 4s windows · Mid-phrase break signal{" "}
                  <strong>{report.delivery.observations.student_model.mean_gap_risk.toFixed(2)}</strong>
                  {report.delivery.observations.student_model.max_gap_risk >= 0.65 && report.delivery.observations.student_model.max_gap_at_s != null
                    ? ` (peak ${report.delivery.observations.student_model.max_gap_risk.toFixed(2)} at ${report.delivery.observations.student_model.max_gap_at_s}s)`
                    : ""}
                  {" · "}Phrase-end fade signal{" "}
                  <strong>{report.delivery.observations.student_model.mean_fade_risk.toFixed(2)}</strong>
                  {report.delivery.observations.student_model.max_fade_risk >= 0.65 && report.delivery.observations.student_model.max_fade_at_s != null
                    ? ` (peak ${report.delivery.observations.student_model.max_fade_risk.toFixed(2)} at ${report.delivery.observations.student_model.max_fade_at_s}s)`
                    : ""}.
                </p>
                <p className="mt-1 text-slate-400">Trained across 10 Indian languages to spot mid-phrase breaks and trailing endings on CPU. Does not score internal emotion or alter sales methodology.</p>
              </div>
            )}
          </div> : report.delivery.status === "rated" ? <>
            <p className="my-3 text-sm text-slate-300">{"silero-v6.3" === report.delivery.detector ? "Silero measured speech and Gemini reviewed" : "Gemini reviewed"} {report.delivery.seconds} seconds of sampled speech. {report.delivery.confidence_method?.startsWith("continuity-") ? "Confidence estimates vocal steadiness from repeated pauses and fading phrase endings. Gemini rates modulation separately. Neither score measures how you felt." : "Confidence describes how steady the delivery sounded."}</p>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[["Combined",report.combined_score],["Delivery",report.delivery.score],["Vocal confidence",report.delivery.confidence],["Modulation",report.delivery.modulation]].map(([label,score])=>
                <div key={label} className="surface-recessed rounded-xl p-3"><div className="text-xs text-slate-300">{label}</div><strong className="text-2xl text-teal-200">{score??"—"}</strong> / 100</div>)}
            </div>
            <p className="mt-3 text-xs text-slate-400">Combined score uses 80% sales technique and 20% delivery. The original methodology score stays separate.</p>
            {report.delivery.observations && <div className="mt-4 rounded-2xl border border-teal-300/15 bg-teal-300/5 p-4 text-sm">
              <h3 className="font-semibold text-teal-100">Steadiness evidence · {report.delivery.observations.coverage}</h3>
              <p className="mt-1 text-slate-300">{report.delivery.observations.speech_seconds}s of detected speech · {report.delivery.observations.endings_measured} measurable phrase endings. The full sample is scored together.</p>
              {report.delivery.observations.highlights.map(h=><p className="mt-2" key={h.kind}>
                <strong className="text-teal-200">{h.at}s</strong> · {h.kind === "pause" ? `Longest internal pause (${h.seconds}s). Check whether it gave the listener time to think.` : `The ending dropped by ${h.db} dB. Practise keeping the last word audible.`}
              </p>)}
              {report.delivery.observations.student_model && (
                <div className="mt-3 border-t border-teal-300/15 pt-3 text-xs text-slate-200">
                  <div className="font-semibold text-sky-200">10-Language Neural Acoustic Check (ONNX CPU)</div>
                  <p className="mt-1 text-slate-300">
                    {report.delivery.observations.student_model.windows} single-turn 4s windows · Mid-phrase break signal{" "}
                    <strong>{report.delivery.observations.student_model.mean_gap_risk.toFixed(2)}</strong>
                    {report.delivery.observations.student_model.max_gap_risk >= 0.65 && report.delivery.observations.student_model.max_gap_at_s != null
                      ? ` (peak ${report.delivery.observations.student_model.max_gap_risk.toFixed(2)} at ${report.delivery.observations.student_model.max_gap_at_s}s)`
                      : ""}
                    {" · "}Phrase-end fade signal{" "}
                    <strong>{report.delivery.observations.student_model.mean_fade_risk.toFixed(2)}</strong>
                    {report.delivery.observations.student_model.max_fade_risk >= 0.65 && report.delivery.observations.student_model.max_fade_at_s != null
                      ? ` (peak ${report.delivery.observations.student_model.max_fade_risk.toFixed(2)} at ${report.delivery.observations.student_model.max_fade_at_s}s)`
                      : ""}.
                  </p>
                  <p className="mt-1 text-slate-400">Trained across 10 Indian languages to spot mid-phrase breaks and trailing endings on CPU. Does not score internal emotion or alter sales methodology.</p>
                </div>
              )}
            </div>}
            {!!report.delivery.sections?.length && <div className="mt-4">
              <h3 className="text-sm font-semibold">How your delivery changed</h3>
              <div className="my-2 grid gap-2 sm:grid-cols-3">
                {report.delivery.sections.map((part, index) => (
                  <div key={index} className="surface-recessed rounded-xl p-3 text-sm">
                    <strong className="text-teal-200">{report.delivery?.sections?.length === 1 ? "Sample" : ["Opening", "Middle", "Close"][index]}{part.start_s != null && ` · ${part.start_s}–${part.end_s}s`}</strong>
                    {part.pitch_span_semitones == null ? <p>Too little voiced audio</p> : <>
                      {part.confidence != null && <p className="my-2 font-medium">Confidence {part.confidence} · Modulation {part.modulation ?? "-"}</p>}
                      {part.tone && <div className="my-3 border-l-2 border-teal-300/50 pl-3">
                        <span className="text-xs uppercase tracking-wide text-teal-200">Perceived tone · {part.tone}</span>
                        <p className="mt-1 text-slate-200">{part.tone_cue}</p>
                      </div>}
                      {part.coverage === "limited" && <p className="text-xs text-amber-200">Limited speech in this interval</p>}
                      <p>Pitch span · {part.pitch_span_semitones} semitones</p>
                      <p>Time in pauses · {part.pause_fraction_percent}%</p>
                      {part.relative_level_db != null && <p>Level vs. this call · {part.relative_level_db > 0 ? "+" : ""}{part.relative_level_db} dB</p>}
                      {part.level_span_db != null && <p>Volume range · {part.level_span_db} dB</p>}
                      {part.ending_drop_db != null && <p>Median ending was {Math.abs(part.ending_drop_db)} dB {part.ending_drop_db >= 0 ? "softer" : "louder"} across {part.endings_measured} phrases.</p>}
                      {part.fillers != null && <p className="mt-2">Fillers {part.fillers} · Repeats {part.repetitions} · Restarts {part.restarts}</p>}
                      {part.tip && <p className="mt-2 text-teal-100">{part.tip}</p>}
                    </>}
                  </div>
                ))}
              </div>
              <p className="text-xs text-slate-400">Times refer to sampled mic audio, excluding buyer turns. Pitch span covers the middle 80% of voiced pitch. Pauses count gaps of at least 0.3 seconds. Longer pauses can be deliberate.</p>
            </div>}
            <Fluency report={report.delivery} />
            <p className="mt-4 text-sm">{report.delivery.evidence}</p>
            <p className="mt-2 text-sm text-teal-200"><strong>Try next time</strong> · {report.delivery.exercise}</p>
          </> : <p className="mt-2 text-sm text-slate-300">{report.delivery.status==="unavailable"?"Voice review was unavailable.":report.delivery.reason==="clipping"?"Mic audio was distorted. Lower your microphone gain and try again.":"No usable speech sample. Use server audio and speak for a few seconds."} Your sales score is unaffected.</p>}
        </section>}

        {/* Achievements */}
        {report.earned_achievements.length > 0 && (
          <section className="animate-fade-up rounded-3xl border border-emerald-500/25 bg-emerald-500/[0.06] p-5">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-emerald-300">
              Skill Achievements Earned
            </h2>
            <div className="grid gap-3 sm:grid-cols-2">
              {report.earned_achievements.map((ach) => (
                <div key={ach.id} className="rounded-2xl border border-emerald-500/20 bg-[#0c2d52]/68 p-4">
                  <div className="text-sm font-bold text-white">{ach.title}</div>
                  <p className="mt-1 text-xs leading-relaxed text-zinc-400">{ach.reason}</p>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Methodology Scorecard */}
        {report.methodology_scorecard && (
          <section className="glass-panel animate-fade-up rounded-3xl p-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-center gap-4">
                <Hero3DOrb
                  size={84}
                  active
                  tone={
                    report.outcome === "purchased"
                      ? "emerald"
                      : report.outcome === "hung_up"
                      ? "rose"
                      : "sky"
                  }
                  className="hidden sm:block"
                />
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-base font-bold text-white">Methodology Scorecard</h2>
                    <span className="rounded-full border border-sky-300/30 bg-sky-400/10 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-sky-100">
                      {report.methodology_scorecard.framework_summary}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-sky-100/75">
                    Deterministic stage-by-stage evaluation anchored in real transcript turns and hidden state deltas.
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-3">
                <span
                  className={`animate-scale-in hidden -rotate-6 select-none rounded-lg border-2 px-2.5 py-1 font-mono text-[10px] font-black uppercase tracking-widest sm:inline-block ${
                    report.outcome === "purchased"
                      ? "border-emerald-400/70 bg-emerald-500/10 text-emerald-300"
                      : report.outcome === "disqualified_cleanly"
                      ? "border-sky-400/70 bg-sky-500/10 text-sky-300"
                      : report.outcome === "hung_up"
                      ? "border-rose-400/70 bg-rose-500/10 text-rose-300"
                      : report.methodology_scorecard.overall_score >= 72
                      ? "border-emerald-400/70 bg-emerald-500/10 text-emerald-300"
                      : "border-amber-400/70 bg-amber-500/10 text-amber-300"
                  }`}
                >
                  {report.outcome === "purchased"
                    ? "CLOSED"
                    : report.outcome === "disqualified_cleanly"
                    ? "CLEAN EXIT"
                    : report.outcome === "hung_up"
                    ? "HUNG UP"
                    : report.methodology_scorecard.overall_score >= 72
                    ? "SOLID PITCH"
                    : "NEEDS DRILL"}
                </span>
                <AnimatedScoreRing
                  score={report.methodology_scorecard.overall_score}
                  size={84}
                  strokeWidth={6}
                  label="Score"
                />
                <div
                  className={`flex h-12 w-12 items-center justify-center rounded-2xl border text-lg font-extrabold ${
                    report.methodology_scorecard.grade === "S" || report.methodology_scorecard.grade === "A"
                      ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                      : report.methodology_scorecard.grade === "B"
                      ? "border-sky-500/40 bg-sky-500/15 text-sky-300"
                      : report.methodology_scorecard.grade === "C"
                      ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
                      : "border-rose-500/40 bg-rose-500/15 text-rose-300"
                  }`}
                >
                  {report.methodology_scorecard.grade}
                </div>
              </div>
            </div>

            <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {report.methodology_scorecard.stages.map((stage) => {
                const tone =
                  stage.status === "strong"
                    ? "border-emerald-500/25 bg-emerald-500/[0.05]"
                    : stage.status === "partial"
                    ? "border-amber-500/25 bg-amber-500/[0.04]"
                    : "border-rose-500/20 bg-rose-500/[0.04]";
                const barTone =
                  stage.status === "strong"
                    ? "bg-emerald-400"
                    : stage.status === "partial"
                    ? "bg-amber-400"
                    : "bg-rose-400";
                return (
                  <div key={stage.key} className={`rounded-2xl border p-4 text-xs ${tone}`}>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <span className="inline-block rounded border border-sky-200/[0.22] bg-white/[0.05] px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-sky-100">
                          {stage.framework_tag}
                        </span>
                        <h3 className="mt-1.5 font-semibold text-white">{stage.label}</h3>
                      </div>
                      <span className="font-mono text-sm font-bold text-zinc-100">{stage.score}</span>
                    </div>
                    <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-white/[0.08]">
                      <div
                        className={`h-full rounded-full transition-all ${barTone}`}
                        style={{ width: `${Math.max(4, Math.min(100, stage.score))}%` }}
                      />
                    </div>
                    <p className="mt-2.5 leading-relaxed text-zinc-300">{stage.evidence_summary}</p>
                    {stage.evidence_turn_indices && stage.evidence_turn_indices.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1">
                        {stage.evidence_turn_indices.map((ti) => (
                          <span
                            key={ti}
                            className="rounded bg-white/[0.06] px-1.5 py-0.5 font-mono text-[10px] text-zinc-400"
                          >
                            Turn #{ti}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {/* Sarvam AI Stack Used Strip */}
        {report.sarvam_stack_used && report.sarvam_stack_used.length > 0 && (
          <section className="surface-recessed animate-fade-up flex flex-wrap items-center gap-2 rounded-2xl px-4 py-3 text-xs">
            <span className="mr-1 font-semibold uppercase tracking-wider text-sky-200">
              Sarvam AI Stack Used
            </span>
            {report.sarvam_stack_used.map((badge) => (
              <span
                key={badge.key}
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-medium ${
                  badge.active
                    ? "border-emerald-500/35 bg-emerald-500/12 text-emerald-200"
                    : "border-sky-200/[0.16] bg-white/[0.02] text-slate-400"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    badge.active ? "bg-emerald-400" : "bg-zinc-600"
                  }`}
                />
                {badge.product}
              </span>
            ))}
          </section>
        )}

        {/* Expandable "Who Checked This" Pipeline Provenance */}
        <section className="surface-recessed animate-fade-up rounded-2xl border-dashed border-slate-400/25 px-4 py-3 text-xs">
          <button
            type="button"
            aria-expanded={showProvenance}
            onClick={() => setShowProvenance((v) => !v)}
            className="flex w-full items-center justify-between gap-2 text-left text-zinc-300 transition hover:text-white"
          >
            <span className="flex items-center gap-2 font-semibold">
              <span className="text-[10px] text-rose-400">{showProvenance ? "▾" : "▸"}</span>
              Who Checked This
              <span className="rounded-full border border-sky-200/[0.22] bg-white/[0.04] px-2 py-0.5 font-mono text-[10px] font-normal text-zinc-400">
                {(report.sarvam_stack_used || []).filter((b) => b.active).length} active checks
              </span>
            </span>
            <span className="text-[11px] text-slate-400">
              {showProvenance ? "Hide pipeline" : "View scoring provenance"}
            </span>
          </button>
          {showProvenance && (
            <div className="mt-3 grid gap-2 border-t border-sky-200/[0.15] pt-3 sm:grid-cols-3">
              <div className="rounded-xl border border-sky-200/[0.15] bg-[#071f3b]/65 p-3">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  Deterministic Engine
                </div>
                <div className="mt-1 font-mono text-[11px] text-zinc-200">
                  {sessionDetails?.turns.length ?? 0} turns · 6-stage rubric · 0 LLM-invented scores
                </div>
              </div>
              <div className="rounded-xl border border-sky-200/[0.15] bg-[#071f3b]/65 p-3">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  In-Call RAG Audit
                </div>
                <div className="mt-1 font-mono text-[11px] text-zinc-200">
                  {report.behind_the_curtain.rag_audit?.documents_shared ?? 0} docs ·{" "}
                  {report.behind_the_curtain.rag_audit?.confirmed_claims ?? 0} verified ·{" "}
                  {report.behind_the_curtain.rag_audit?.mismatched_claims ?? 0} flagged
                </div>
              </div>
              <div className="rounded-xl border border-sky-200/[0.15] bg-[#071f3b]/65 p-3">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  Hidden Truth Barrier
                </div>
                <div className="mt-1 font-mono text-[11px] text-emerald-300">
                  Anti-injection locked · Verbatim quote matched
                </div>
              </div>
            </div>
          )}
        </section>

        {privateCoach && (
          <section className="surface-recessed rounded-2xl p-5">
            <h2 className="font-semibold text-sky-200">Private practice coach</h2>
            <p className="my-2 text-sm text-slate-300">Send your recommended skill, score, difficulty and practice goal to the organization’s Sarvam agent. One turn per request. Your transcript stays here.</p>
            <button type="button" className="btn-glass rounded-lg px-3 py-2" disabled={coachPending} onClick={requestCoach}>
              {coachPending ? "Preparing your drill..." : "Get a practice objection"}
            </button>
            <p className="mt-3 whitespace-pre-line text-sm" aria-live="polite">{coachResult}</p>
          </section>
        )}
        {/* Sarvam Dictate + Sarvam Voice Agents (Samvaad) & Cowork MCP */}
        <DebriefIntegrationsCard
          translateLanguages={TRANSLATE_LANGUAGES}
          dictateLang={dictateLang}
          onDictateLangChange={setDictateLang}
          dictating={dictating}
          recordingNote={recordingNote}
          dictateError={dictateError}
          dictatedNotes={report.dictated_notes || []}
          showRawDictationId={showRawDictationId}
          onToggleRawDictation={setShowRawDictationId}
          copiedNoteId={copiedNoteId}
          onCopyNote={(id, text) => {
            void navigator.clipboard.writeText(text);
            setCopiedNoteId(id);
            setTimeout(() => setCopiedNoteId(null), 1500);
          }}
          onToggleRecordNote={() => void toggleRecordDictatedNote()}
          onUploadNoteFile={(file) => void submitDictatedAudio(file)}
          samvaadLoading={samvaadLoading}
          samvaadSummary={samvaadSummary}
          coachScriptFallback={report.voice_agent_handoff?.coach_script}
          samvaadCopied={samvaadCopied}
          onPlaySpokenCoachDebrief={() => void handlePlaySpokenCoachDebrief()}
          onTestSamvaadTool={() => void handleTestSamvaadTool()}
          onCopySamvaadBlueprint={() => void handleCopySamvaadBlueprint()}
          prospectFirstName={prospectFirstName}
          coworkLoading={coworkLoading}
          coworkError={coworkError}
          coworkActions={coworkActions}
          coworkInstruction={coworkInstruction}
          onCoworkInstructionChange={setCoworkInstruction}
          coworkChannel={coworkChannel}
          onCoworkChannelChange={setCoworkChannel}
          coworkRecipientEmail={coworkRecipientEmail}
          onCoworkRecipientEmailChange={setCoworkRecipientEmail}
          copiedCoworkActionId={copiedCoworkActionId}
          onCopyCoworkAction={(id, text) => {
            void navigator.clipboard.writeText(text);
            setCopiedCoworkActionId(id);
            setTimeout(() => setCopiedCoworkActionId(null), 1500);
          }}
          onExecuteCoworkAction={(instr, ch) => void handleExecuteCoworkAction(instr, ch)}
        />

        {/* Actionable Follow-Up & Next Drill */}
        {report.followup_artifacts && (
          <section className="surface-card animate-fade-up rounded-3xl border-sky-400/25 p-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h2 className="text-base font-bold text-white">Actionable Follow-Up &amp; Next Drill</h2>
                <p className="mt-1 text-xs text-zinc-400">
                  Send a grounded post-call recap or launch a targeted rematch on your weakest skill.
                </p>
              </div>
              <button
                type="button"
                disabled={launchingDrill || launchingFollowUp || branchingTurn !== null}
                onClick={() => void handleStartRecommendedDrill()}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-sky-400 to-blue-500 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-violet-950/40 transition hover:brightness-110 disabled:opacity-50"
              >
                {launchingDrill ? "Launching Drill..." : "Practice Recommended Drill →"}
              </button>
            </div>

            <div className="mt-4 grid gap-5 lg:grid-cols-12">
              <div className="space-y-3 surface-recessed rounded-2xl p-4 text-xs lg:col-span-7">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div role="tablist" className="inline-flex rounded-xl border border-sky-200/[0.18] bg-[#0d3056]/62 p-1">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={recapTab === "whatsapp"}
                      onClick={() => setRecapTab("whatsapp")}
                      className={`rounded-lg px-3 py-1 text-[11px] font-semibold transition ${
                        recapTab === "whatsapp"
                          ? "bg-emerald-500/20 text-emerald-200"
                          : "text-zinc-400 hover:text-zinc-200"
                      }`}
                    >
                      WhatsApp Recap
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={recapTab === "email"}
                      onClick={() => setRecapTab("email")}
                      className={`rounded-lg px-3 py-1 text-[11px] font-semibold transition ${
                        recapTab === "email"
                          ? "bg-sky-500/20 text-sky-200"
                          : "text-zinc-400 hover:text-zinc-200"
                      }`}
                    >
                      Email Recap
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      void handleCopyRecap(
                        recapTab === "whatsapp"
                          ? report.followup_artifacts!.whatsapp_recap
                          : `Subject: ${report.followup_artifacts!.email_subject}\n\n${report.followup_artifacts!.email_body}`
                      )
                    }
                    className="rounded-lg border border-sky-200/[0.22] bg-white/[0.05] px-2.5 py-1 text-[11px] font-medium text-zinc-200 transition hover:bg-white/[0.1]"
                  >
                    {copiedRecap ? "Copied ✓" : "Copy Recap"}
                  </button>
                </div>

                {recapTab === "whatsapp" ? (
                  <p className="whitespace-pre-wrap break-words rounded-xl border border-sky-200/[0.15] bg-[#0c2d52]/60 p-3.5 leading-relaxed text-zinc-200">
                    {report.followup_artifacts.whatsapp_recap}
                  </p>
                ) : (
                  <div className="space-y-2 rounded-xl border border-sky-200/[0.15] bg-[#0c2d52]/60 p-3.5">
                    <div className="text-[11px] font-semibold text-sky-200">
                      Subject: {report.followup_artifacts.email_subject}
                    </div>
                    <p className="whitespace-pre-wrap break-words leading-relaxed text-zinc-300">
                      {report.followup_artifacts.email_body}
                    </p>
                  </div>
                )}
              </div>

              <div className="flex flex-col justify-between rounded-2xl border border-sky-300/25 bg-sky-400/[0.06] p-4 text-xs lg:col-span-5">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-sky-200">
                      Recommended Drill
                    </span>
                    <span className="rounded-full border border-sky-200/[0.22] bg-white/[0.06] px-2 py-0.5 text-[10px] capitalize text-zinc-200">
                      {report.followup_artifacts.recommended_drill.difficulty}
                    </span>
                    <span className="rounded-full border border-sky-300/30 bg-sky-400/15 px-2 py-0.5 text-[10px] text-sky-100">
                      {report.followup_artifacts.recommended_drill.skill_label}
                    </span>
                  </div>
                  <h3 className="text-sm font-bold text-white">
                    {report.followup_artifacts.recommended_drill.title}
                  </h3>
                  <p className="leading-relaxed text-zinc-300">
                    {report.followup_artifacts.recommended_drill.goal_tip}
                  </p>
                </div>
                <div className="mt-3 border-t border-sky-200/[0.18] pt-2.5 text-[11px] text-zinc-400">
                  Target Persona:{" "}
                  <strong className="capitalize text-zinc-200">
                    {report.followup_artifacts.recommended_drill.archetype_override.replace(/_/g, " ")}
                  </strong>
                </div>
              </div>
            </div>
          </section>
        )}

        {/* Behind the Curtain Truth Table */}
        <section className="animate-fade-up surface-card rounded-3xl p-6">
          <h2 className="text-base font-bold text-white">Customer Claim vs. Hidden Reality</h2>
          <p className="mt-1 text-xs text-zinc-400">
            What {prospectName} showed you on the call compared to their actual internal state.
          </p>

          <div
            tabIndex={0}
            role="region"
            aria-labelledby={truthCaptionId}
            className="truth-table-wrapper mt-4 overflow-hidden rounded-2xl border border-sky-200/[0.16]"
          >
            <table className="text-left text-xs">
              <caption id={truthCaptionId} className="sr-only">
                Comparison of what the customer claimed versus hidden ground truth
              </caption>
              <thead className="bg-[#060f1d]/80 text-[11px] uppercase tracking-wider text-slate-300">
                <tr>
                  <th className="p-3.5 font-semibold">Dimension</th>
                  <th className="p-3.5 font-semibold">What They Showed / Bluffed</th>
                  <th className="p-3.5 font-semibold">Actual Hidden Truth</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                <tr className="bg-white/[0.01]">
                  <th className="p-3.5 font-medium text-zinc-200">Budget &amp; Willingness</th>
                  <td data-label="Customer Claim" className="p-3.5 text-amber-300">
                    {bud.what_customer_claimed_budget != null
                      ? `Claimed max ₹${bud.what_customer_claimed_budget.toLocaleString("en-IN")}`
                      : "Withheld exact budget"}
                  </td>
                  <td data-label="Actual Truth" className="p-3.5 font-mono text-emerald-300">
                    ₹{bud.initial_reservation_price.toLocaleString("en-IN")} → ₹
                    {bud.final_reservation_price.toLocaleString("en-IN")} (Cap ₹
                    {bud.actual_hard_budget_cap.toLocaleString("en-IN")})
                  </td>
                </tr>
                <tr>
                  <th className="p-3.5 font-medium text-zinc-200">Price Protection</th>
                  <td data-label="List Price" className="p-3.5 font-mono text-zinc-300">
                    ₹{bud.product_list_price.toLocaleString("en-IN")}
                  </td>
                  <td data-label="Your Lowest Offer" className="p-3.5 text-zinc-200">
                    {bud.lowest_price_you_offered != null
                      ? `₹${bud.lowest_price_you_offered.toLocaleString("en-IN")}`
                      : "Held full list price"}
                  </td>
                </tr>
                <tr className="bg-white/[0.01]">
                  <th className="p-3.5 font-medium text-zinc-200">Competitor Comparison</th>
                  <td
                    data-label="Claimed Offer"
                    className={`p-3.5 ${
                      comp.competitor_mentioned_on_call === false ? "text-zinc-400" : "text-amber-300"
                    }`}
                  >
                    {comp.competitor_mentioned_on_call === false ? (
                      "Not brought up on call"
                    ) : (
                      <>
                        {comp.competitor_name || "Alternative"} at{" "}
                        {comp.claimed_competitor_price != null
                          ? `₹${comp.claimed_competitor_price.toLocaleString("en-IN")}`
                          : "unspecified"}
                        {comp.was_bluffing_lower ? " (Bluff)" : ""}
                      </>
                    )}
                  </td>
                  <td data-label="Actual Offer" className="p-3.5 font-mono text-zinc-200">
                    {comp.actual_competitor_price != null
                      ? `${comp.competitor_name || "Actual"}: ₹${comp.actual_competitor_price.toLocaleString("en-IN")}`
                      : "Not applicable / none"}
                  </td>
                </tr>
                <tr>
                  <th className="p-3.5 font-medium text-zinc-200">Decision Authority</th>
                  <td
                    data-label="Stated Authority"
                    className={`p-3.5 ${
                      auth.stakeholder_mentioned_on_call === false ? "text-zinc-400" : "text-zinc-300"
                    }`}
                  >
                    {auth.final_decision_maker === "self"
                      ? "Self (no stakeholder raised)"
                      : auth.stakeholder_mentioned_on_call === false
                      ? "Not brought up on call"
                      : `Mentioned: ${auth.final_decision_maker}`}
                  </td>
                  <td data-label="Authority Truth" className="p-3.5 text-zinc-200">
                    {auth.was_using_stakeholder_as_fake_excuse
                      ? "Fake excuse — actually independent decision-maker"
                      : auth.approval_truly_required
                      ? `Genuine approval required from ${auth.final_decision_maker}`
                      : "Independent decision-maker"}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        {/* Persona Self-Memory & Backstory Revealed */}
        {selfMemory && (
          <section className="animate-fade-up surface-card rounded-3xl p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-bold text-white">Persona Backstory &amp; Self-Memory</h2>
                <p className="mt-1 text-xs text-zinc-400">
                  The private life context {prospectFirstName} stayed consistent with throughout the call.
                </p>
              </div>
              <span className="rounded-full border border-sky-300/30 bg-sky-400/10 px-3 py-1 text-[11px] font-medium text-sky-200">
                Self-Memory Active
              </span>
            </div>

            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {[
                { label: "Buying For", value: selfMemory.buying_for },
                { label: "Current Situation", value: selfMemory.current_situation },
                { label: "Specific Pain Point", value: selfMemory.specific_pain_point },
                { label: "Daily Context", value: selfMemory.daily_context },
                { label: "Family / Team Context", value: selfMemory.family_or_team_context },
                { label: "Current Alternative", value: selfMemory.current_alternative_used },
              ]
                .filter((item) => item.value && item.value.trim().length > 0)
                .map((item) => (
                  <div
                    key={item.label}
                    className="surface-recessed rounded-2xl p-3.5 text-xs"
                  >
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                      {item.label}
                    </div>
                    <p className="mt-1 break-words leading-relaxed text-zinc-200">{item.value}</p>
                  </div>
                ))}
            </div>

            {selfMemory.personal_facts_disclosed && selfMemory.personal_facts_disclosed.length > 0 && (
              <div className="mt-4 rounded-2xl border border-sky-300/20 bg-sky-400/[0.05] p-3.5 text-xs">
                <div className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-sky-200">
                  Personal Facts Disclosed Aloud on Call
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {selfMemory.personal_facts_disclosed.map((fact, idx) => (
                    <span
                      key={idx}
                      className="rounded-lg border border-sky-300/25 bg-[#082242]/74 px-2.5 py-1 text-[11px] text-zinc-200"
                    >
                      {fact}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </section>
        )}

        {/* Visual Psychology Trajectory */}
        {trajectory.length > 0 && (
          <section className="animate-fade-up surface-card rounded-3xl p-6">
            <h2 className="text-base font-bold text-white">Customer Psychology Trajectory</h2>
            <p className="mt-1 mb-4 text-xs text-zinc-400">
              How {prospectFirstName}&apos;s hidden trust, patience, and perceived value shifted across each turn.
            </p>
            <TrajectoryChart points={trajectory} />
          </section>
        )}

        {/* Hidden Misconceptions Audit */}
        {misc && misc.initial_misconceptions.length > 0 && (
          <section className="animate-fade-up surface-card rounded-3xl p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-bold text-white">Hidden Misconceptions Audit</h2>
                <p className="mt-1 text-xs text-zinc-400">
                  Skeptical beliefs the prospect held entering the call — and which ones you overcame.
                </p>
              </div>
              <span className="rounded-full border border-sky-200/[0.18] bg-white/[0.04] px-3 py-1 font-mono text-[11px] text-zinc-300">
                {misc.resolved_by_you.length}/{misc.initial_misconceptions.length} resolved
              </span>
            </div>
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              {misc.initial_misconceptions.map((belief, idx) => {
                const resolved = misc.resolved_by_you.includes(belief);
                return (
                  <div
                    key={idx}
                    className={`flex items-start gap-3 rounded-2xl border p-4 text-xs ${
                      resolved
                        ? "border-emerald-500/25 bg-emerald-500/[0.06]"
                        : "border-amber-500/20 bg-amber-500/[0.05]"
                    }`}
                  >
                    <span
                      className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold ${
                        resolved
                          ? "bg-emerald-500/20 text-emerald-300"
                          : "bg-amber-500/20 text-amber-300"
                      }`}
                    >
                      {resolved ? "✓" : "!"}
                    </span>
                    <div className="min-w-0">
                      <div
                        className={`text-[10px] font-semibold uppercase tracking-wider ${
                          resolved ? "text-emerald-300" : "text-amber-300"
                        }`}
                      >
                        {resolved ? "Resolved by You" : "Left Unresolved"}
                      </div>
                      <p className="mt-1 break-words leading-relaxed text-zinc-200">{belief}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {/* RAG Groundedness Audit */}
        {btc.rag_audit && btc.rag_audit.documents_shared > 0 && (
          <section className="animate-fade-up surface-card rounded-3xl border-sky-400/25 p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-bold text-white">RAG Groundedness Audit</h2>
                <p className="mt-1 text-xs text-zinc-400">
                  Cross-check of spoken product/pricing/SLA claims against documents you shared mid-call.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                <span className="rounded-full border border-sky-200/[0.22] bg-white/[0.04] px-2.5 py-1 text-zinc-300">
                  {btc.rag_audit.documents_shared} doc{btc.rag_audit.documents_shared === 1 ? "" : "s"}
                </span>
                <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-emerald-300">
                  {btc.rag_audit.confirmed_claims} confirmed
                </span>
                <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-1 text-amber-300">
                  {btc.rag_audit.mismatched_claims} mismatch{btc.rag_audit.mismatched_claims === 1 ? "" : "es"}
                </span>
              </div>
            </div>

            {btc.rag_audit.events && btc.rag_audit.events.length > 0 ? (
              <div className="mt-4 space-y-2.5">
                {btc.rag_audit.events.map((ev, idx) => (
                  <div
                    key={`${ev.turn_index}-${idx}`}
                    className={`rounded-2xl border p-4 text-xs ${
                      ev.status === "confirmed"
                        ? "border-emerald-500/25 bg-emerald-500/[0.05]"
                        : ev.status === "mismatch"
                        ? "border-amber-500/30 bg-amber-500/[0.06]"
                        : "border-sky-500/25 bg-sky-500/[0.05]"
                    }`}
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-white/[0.07] px-1.5 py-0.5 font-mono text-[10px] text-zinc-300">
                        Turn #{ev.turn_index}
                      </span>
                      <span
                        className={`text-[11px] font-semibold uppercase tracking-wider ${
                          ev.status === "confirmed"
                            ? "text-emerald-300"
                            : ev.status === "mismatch"
                            ? "text-amber-300"
                            : "text-sky-300"
                        }`}
                      >
                        {ev.status === "confirmed"
                          ? "Confirmed ✓"
                          : ev.status === "mismatch"
                          ? "Mismatch ⚠"
                          : "Referenced"}
                      </span>
                    </div>
                    {ev.summary && <p className="mt-1.5 text-zinc-200">{ev.summary}</p>}
                    {ev.citations && ev.citations.length > 0 && (
                      <div className="mt-2 grid gap-2 sm:grid-cols-2">
                        {ev.citations.map((cit, cIdx) => (
                          <div
                            key={`${cit.filename}-${cit.chunk_idx}-${cIdx}`}
                            className="rounded-xl border border-sky-200/[0.16] bg-[#082242]/60 p-2.5 text-[11px]"
                          >
                            <div className="flex items-center justify-between gap-2 font-mono text-[10px] text-zinc-400">
                              <span className="font-semibold text-zinc-200">{cit.metric.replace(/_/g, " ")}</span>
                              <span>
                                {cit.filename} #{cit.chunk_idx}
                              </span>
                            </div>
                            <div className="mt-1 text-zinc-300">
                              Spoken: <strong>{cit.spoken_value}</strong> vs Doc: <strong>{cit.doc_value}</strong>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-3 text-xs text-zinc-400">
                Documents were uploaded and indexed for buyer context during this call.
              </p>
            )}
          </section>
        )}

        {/* Strengths & Mistakes */}
        <div className="grid gap-6 md:grid-cols-2">
          <section className="animate-fade-up space-y-3 surface-card rounded-3xl p-5">
            <h2 className="text-sm font-bold text-emerald-400">
              What You Did Well {showTranslated && translatedDebrief ? `(${translatedDebrief.target_language_code})` : ""}
            </h2>
            {report.what_went_well.length === 0 ? (
              <p className="text-xs text-zinc-400">
                Complete a longer discovery and pitch exchange to unlock specific strength highlights.
              </p>
            ) : (
              (showTranslated && translatedDebrief?.what_went_well?.length
                ? translatedDebrief.what_went_well
                : report.what_went_well
              ).map((item, i) => (
                <div key={i} className="surface-recessed space-y-2 rounded-2xl p-4 text-xs">
                  <span className="font-mono text-[10px] text-zinc-400">Turn #{item.turn_index}</span>
                  <blockquote className="break-words border-l-2 border-emerald-500 pl-3 italic text-zinc-200">
                    &ldquo;{item.quote}&rdquo;
                  </blockquote>
                  <p className="break-words leading-relaxed text-zinc-400">{item.insight}</p>
                </div>
              ))
            )}
          </section>

          <section className="animate-fade-up space-y-3 surface-card rounded-3xl p-5">
            <h2 className="text-sm font-bold text-rose-400">
              Mistakes &amp; Missed Opportunities {showTranslated && translatedDebrief ? `(${translatedDebrief.target_language_code})` : ""}
            </h2>
            {report.mistakes_and_missed_opportunities.length === 0 ? (
              <p className="text-xs text-zinc-400">No major mistakes flagged in this session.</p>
            ) : (
              (showTranslated && translatedDebrief?.mistakes_and_missed_opportunities?.length
                ? translatedDebrief.mistakes_and_missed_opportunities
                : report.mistakes_and_missed_opportunities
              ).map((m, i) => (
                <div key={i} className="surface-recessed space-y-2 rounded-2xl p-4 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => jumpToTranscriptTurn(m.turn_index)}
                      title="Jump to this turn in the transcript"
                      className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/45 bg-rose-500/10 px-2 py-0.5 font-mono text-[10px] font-bold text-rose-300 transition hover:bg-rose-500/20"
                    >
                      <span className="flex h-4 w-4 items-center justify-center rounded-full bg-rose-500 text-[9px] text-white">
                        {i + 1}
                      </span>
                      Turn #{m.turn_index} ↗
                    </button>
                  </div>
                  <blockquote className="break-words border-l-2 border-rose-500 pl-3 italic text-zinc-200">
                    &ldquo;{m.quote}&rdquo;
                  </blockquote>
                  <p className="break-words leading-relaxed text-zinc-400">
                    {m.what_went_wrong || m.insight}
                  </p>
                </div>
              ))
            )}
          </section>
        </div>

        {/* Better Rewrites */}
        <section className="animate-fade-up space-y-3 surface-card rounded-3xl p-6">
          <h2 className="text-sm font-bold text-sky-200">
            What You Could Have Said Instead {showTranslated && translatedDebrief ? `(${translatedDebrief.target_language_code})` : ""}
          </h2>
          {report.what_to_say_instead.length === 0 ? (
            <p className="text-xs text-zinc-400">Try Hard mode to unlock deeper objection-handling rewrites.</p>
          ) : (
            <div className="space-y-3">
              {(showTranslated && translatedDebrief?.what_to_say_instead?.length
                ? translatedDebrief.what_to_say_instead
                : report.what_to_say_instead
              ).map((alt, i) => {
                const practiced = practicedFixes.includes(i);
                return (
                  <div
                    key={i}
                    className={`space-y-2.5 rounded-2xl border p-4 text-xs transition ${
                      practiced
                        ? "border-emerald-500/35 bg-emerald-500/[0.05]"
                        : "border-sky-200/[0.15] bg-[#082242]/60"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => jumpToTranscriptTurn(alt.turn_index)}
                        className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/40 bg-rose-500/10 px-2 py-0.5 font-mono text-[10px] font-bold text-rose-300 transition hover:bg-rose-500/20"
                      >
                        <span className="flex h-4 w-4 items-center justify-center rounded-full bg-rose-500 text-[9px] text-white">
                          {i + 1}
                        </span>
                        Turn #{alt.turn_index} ↗
                      </button>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => speakBetterLine(alt.better_response)}
                          className="rounded-lg border border-sky-200/[0.22] bg-white/[0.04] px-2.5 py-1 text-[10px] font-semibold text-zinc-200 transition hover:bg-white/[0.1]"
                        >
                          Hear It
                        </button>
                        <button
                          type="button"
                          aria-pressed={practiced}
                          onClick={() => togglePracticedFix(i)}
                          className={`rounded-lg border px-2.5 py-1 text-[10px] font-semibold transition ${
                            practiced
                              ? "border-emerald-500/50 bg-emerald-500/20 text-emerald-200"
                              : "border-rose-500/40 bg-rose-500/10 text-rose-200 hover:bg-rose-500/20"
                          }`}
                        >
                          {practiced ? "✓ Practiced" : "Mark Practiced"}
                        </button>
                      </div>
                    </div>
                    <div className="break-words text-zinc-400">
                      Instead of:{" "}
                      <span className="relative inline italic transition">
                        <span className={practiced ? "text-rose-300/75" : "text-zinc-300"}>
                          &ldquo;{alt.original_quote}&rdquo;
                        </span>
                        {practiced && (
                          <svg
                            viewBox="0 0 100 6"
                            preserveAspectRatio="none"
                            aria-hidden="true"
                            className="pointer-events-none absolute inset-x-0 top-1/2 h-2 w-full -translate-y-1/2 overflow-visible"
                          >
                            <path
                              d="M0 3 Q 30 1.5, 55 3.5 T 100 2.5"
                              fill="none"
                              stroke="#f43f5e"
                              strokeWidth="2"
                              strokeLinecap="round"
                              className="animate-draw-strike"
                            />
                          </svg>
                        )}
                      </span>
                    </div>
                    <div
                      className={`break-words rounded-xl border p-3.5 text-zinc-100 transition ${
                        practiced
                          ? "border-emerald-500/35 bg-emerald-500/10"
                          : "border-sky-300/30 bg-sky-400/10"
                      }`}
                    >
                      <strong className={practiced ? "text-emerald-300" : "text-sky-200"}>
                        Try saying:
                      </strong>{" "}
                      &ldquo;{alt.better_response}&rdquo;
                    </div>
                    <p className="break-words leading-relaxed text-zinc-400">
                      <strong className="text-zinc-300">Why it works:</strong> {alt.why_it_works}
                    </p>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Full Transcript Review */}
        {sessionDetails && sessionDetails.turns.length > 0 && (
          <section className="animate-fade-up surface-card rounded-3xl p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-bold text-white">Full Call Transcript</h2>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Review all {sessionDetails.turns.length} turns alongside turn numbers referenced in your coaching report.
                </p>
              </div>
              <button
                type="button"
                aria-expanded={showTranscript}
                onClick={() => setShowTranscript((v) => !v)}
                className="rounded-xl border border-sky-200/[0.22] bg-white/[0.04] px-3.5 py-2 text-xs font-medium text-zinc-200 transition hover:bg-white/[0.08]"
              >
                {showTranscript ? "Hide Transcript" : "Show Full Transcript"}
              </button>
            </div>

            {showTranscript && (
              <div className="mt-4 space-y-3 border-t border-sky-200/[0.15] pt-4">
                {sessionDetails.turns.map((turn) => {
                  const isRep = turn.speaker === "trainee";
                  const isBranchingThis = branchingTurn === turn.turn_index;
                  return (
                    <div
                      id={`debrief-turn-${turn.turn_index}`}
                      key={`${turn.turn_index}-${turn.speaker}`}
                      className={`rounded-2xl border p-3.5 text-xs transition-all duration-300 ${
                        spotlightTurn === turn.turn_index
                          ? "border-rose-400 bg-rose-500/15 ring-2 ring-rose-500/60"
                          : isRep
                          ? "border-sky-300/25 bg-sky-400/[0.08]"
                          : "border-sky-200/[0.15] bg-[#082242]/74"
                      }`}
                    >
                      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded bg-white/[0.06] px-1.5 py-0.5 font-mono text-[10px] text-zinc-400">
                            Turn #{turn.turn_index}
                          </span>
                          <span className={`font-semibold ${isRep ? "text-sky-200" : "text-zinc-200"}`}>
                            {isRep ? "You" : prospectFirstName}
                          </span>
                          {isRep && turn.doc_verification_status && (
                            <span
                              className={`rounded-md border px-1.5 py-0.5 text-[10px] font-medium ${
                                turn.doc_verification_status === "confirmed"
                                  ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
                                  : turn.doc_verification_status === "mismatch"
                                  ? "border-amber-500/40 bg-amber-500/15 text-amber-200"
                                  : "border-sky-500/30 bg-sky-500/10 text-sky-200"
                              }`}
                            >
                              {turn.doc_verification_status === "confirmed"
                                ? "Doc Verified ✓"
                                : turn.doc_verification_status === "mismatch"
                                ? "Doc Mismatch ⚠"
                                : "Doc Referenced"}
                            </span>
                          )}
                          {isRep &&
                            turn.rubric_tags &&
                            turn.rubric_tags.map((tag) => (
                              <span
                                key={tag}
                                className="rounded-md border border-sky-300/25 bg-sky-400/10 px-1.5 py-0.5 font-mono text-[10px] text-sky-100"
                              >
                                {tag.replace(/_/g, " ")}
                              </span>
                            ))}
                        </div>
                        <button
                          type="button"
                          disabled={branchingTurn !== null || launchingFollowUp}
                          onClick={() => void handleRetryBranch(turn.turn_index)}
                          title="Start an isolated practice branch from this turn without overwriting your original call"
                          className="inline-flex items-center gap-1 rounded-lg border border-sky-500/30 bg-sky-500/10 px-2.5 py-1 text-[10px] font-semibold text-sky-200 transition hover:bg-sky-500/20 disabled:opacity-40"
                        >
                          {isBranchingThis ? "Branching..." : "Retry from here"}
                        </button>
                      </div>
                      <p className="whitespace-pre-wrap break-words leading-relaxed text-zinc-200">
                        {turn.transcript}
                      </p>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        )}
      </main>

      {/* Sticky Red-Pen Practice Progress Bar */}
      {report.what_to_say_instead.length > 0 && (() => {
        const totalFixes = report.what_to_say_instead.length;
        const doneFixes = practicedFixes.filter((idx) => idx < totalFixes).length;
        const baseScore = report.methodology_scorecard?.overall_score ?? 0;
        const projected = Math.min(100, baseScore + doneFixes * 6);
        return (
          <div className="surface-elevated animate-slide-up sticky bottom-0 z-20 border-x-0 border-b-0 border-t border-sky-200/20 bg-[#060d1a]/90 px-5 py-3">
            <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 text-xs">
              <div className="flex flex-wrap items-center gap-3">
                <span className="font-semibold text-white">
                  {doneFixes}/{totalFixes} fixes practiced
                </span>
                {report.methodology_scorecard && (
                  <span className="font-mono text-zinc-400">
                    Projected Score:{" "}
                    <span className={doneFixes > 0 ? "text-rose-300 line-through" : "text-zinc-200"}>
                      {baseScore}
                    </span>
                    {doneFixes > 0 && (
                      <span className="ml-1.5 font-bold text-emerald-300">{projected}/100</span>
                    )}
                  </span>
                )}
              </div>
              {report.followup_artifacts && (
                <button
                  type="button"
                  disabled={launchingDrill}
                  onClick={() => void handleStartRecommendedDrill()}
                  className="rounded-xl bg-rose-500 px-4 py-2 text-xs font-semibold text-white transition hover:bg-rose-400 disabled:opacity-50"
                >
                  {launchingDrill ? "Launching..." : "Practice Recommended Drill →"}
                </button>
              )}
            </div>
          </div>
        );
      })()}

      {/* Delete Confirmation Modal */}
      <dialog
        ref={deleteDialogRef}
        aria-labelledby={deleteTitleId}
        onClick={(e) => {
          if (e.target === deleteDialogRef.current && !deleting) {
            deleteDialogRef.current.close();
          }
        }}
        onClose={() => {
          if (deleteDialogRef.current) deleteDialogRef.current.returnValue = "";
          setDeleteError(null);
        }}
        className="surface-elevated m-auto w-[calc(100%-2rem)] max-w-md rounded-3xl p-6 text-slate-100"
      >
        <div className="flex items-start justify-between gap-3">
          <h2 id={deleteTitleId} className="text-lg font-bold text-white">
            Delete This Session Permanently?
          </h2>
          <button
            type="button"
            aria-label="Close modal"
            disabled={deleting}
            onClick={() => deleteDialogRef.current?.close()}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-sky-200/[0.18] bg-white/[0.03] text-zinc-400 transition hover:bg-white/[0.08] hover:text-white disabled:opacity-40"
          >
            ✕
          </button>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-zinc-400">
          This immediately removes the transcript, state snapshots, and coaching report from your local database.
        </p>
        {deleteError && (
          <div
            role="alert"
            className="mt-3 rounded-xl border border-rose-500/35 bg-rose-500/15 px-3 py-2 text-xs text-rose-200"
          >
            {deleteError}
          </div>
        )}
        <div className="mt-6 flex justify-end gap-2 text-xs">
          <button
            type="button"
            autoFocus
            disabled={deleting}
            onClick={() => deleteDialogRef.current?.close()}
            className="rounded-xl border border-sky-200/[0.22] px-4 py-2 text-zinc-300 transition hover:bg-white/[0.06] disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={deleting}
            onClick={handleConfirmDelete}
            className="rounded-xl bg-rose-600 px-4 py-2 font-semibold text-white transition hover:bg-rose-500 disabled:opacity-50"
          >
            {deleting ? "Deleting..." : "Delete Permanently"}
          </button>
        </div>
      </dialog>
    </div>
  );
}
