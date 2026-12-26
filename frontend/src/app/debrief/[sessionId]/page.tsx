"use client";

import { use, useCallback, useEffect, useId, useRef, useState } from "react";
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
  if (outcome === "purchased") return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (outcome === "disqualified_cleanly") return "border-sky-200 bg-sky-50 text-sky-700";
  if (outcome === "hung_up") return "border-rose-200 bg-rose-50 text-rose-700";
  return "border-amber-200 bg-amber-50 text-amber-800";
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
        <div className="flex flex-wrap items-center gap-3.5 text-slate-700">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-emerald-600" />
            Trust ({Math.round(first.trust_score)} → {Math.round(last.trust_score)})
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-amber-600" />
            Patience ({Math.round(first.patience_score)} → {Math.round(last.patience_score)})
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-sky-600" />
            Perceived Value ({Math.round(first.perceived_value_score)} → {Math.round(last.perceived_value_score)})
          </span>
        </div>
        <span
          className={`rounded-lg border px-2.5 py-1 font-mono text-[11px] font-medium ${
            resDelta >= 0
              ? "border-emerald-200 bg-emerald-50 text-emerald-700"
              : "border-rose-200 bg-rose-50 text-rose-700"
          }`}
        >
          Willingness to Pay: ₹{Math.round(first.reservation_price).toLocaleString("en-IN")} → ₹
          {Math.round(last.reservation_price).toLocaleString("en-IN")} (
          {resDelta >= 0 ? "+" : "-"}₹{Math.abs(resDelta).toLocaleString("en-IN")})
        </span>
      </div>

      {/* Responsive SVG Line Chart */}
      <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-slate-50/70 p-3">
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
                  stroke="#e2e8f0"
                  strokeDasharray={tick === 50 ? "3 3" : undefined}
                />
                <text
                  x={padX - 6}
                  y={y + 3}
                  textAnchor="end"
                  fill="#64748b"
                  fontSize="9"
                  fontFamily="monospace"
                >
                  {tick}
                </text>
              </g>
            );
          })}

          {series.length > 1 && (
            <>
              <polyline fill="none" stroke="#059669" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" points={trustLine} />
              <polyline fill="none" stroke="#d97706" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" points={patienceLine} />
              <polyline fill="none" stroke="#0284c7" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" points={valueLine} />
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
                <circle cx={x} cy={yTrust} r="3" fill="#059669" />
                <circle cx={x} cy={yPat} r="3" fill="#d97706" />
                <circle cx={x} cy={yVal} r="3" fill="#0284c7" />
                <text
                  x={x}
                  y={height - 3}
                  textAnchor="middle"
                  fill="#64748b"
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
        <p role="alert" className="text-sm font-medium text-rose-700">
          {error}
        </p>
        <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
          {isActiveSessionError && (
            <Link
              href={`/call/${sessionId}`}
              className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white transition hover:bg-slate-800"
            >
              Return to Active Call
            </Link>
          )}
          <button
            type="button"
            onClick={() => void loadDebrief()}
            className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
          >
            Retry
          </button>
          <Link
            href="/"
            className="rounded-xl border border-sky-300 bg-sky-50 px-4 py-2 text-xs font-semibold text-sky-900 transition hover:bg-sky-100"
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
          <div className="h-5 w-44 animate-pulse rounded-lg bg-slate-200" />
          <div className="h-9 w-32 animate-pulse rounded-xl bg-slate-200" />
        </div>
        <div className="h-28 animate-pulse rounded-3xl border border-slate-200 bg-white shadow-sm" />
        <div className="grid gap-4 sm:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-2xl border border-slate-200 bg-white shadow-sm" />
          ))}
        </div>
        <div className="h-56 animate-pulse rounded-3xl border border-slate-200 bg-white shadow-sm" />
        <p className="text-center text-xs text-slate-500">Analyzing conversation against hidden customer psychology...</p>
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
    <div className="min-h-screen pb-16">
      {/* Top Bar */}
      <nav className="sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-5 py-3.5">
          <Link href="/" className="text-sm font-bold tracking-tight text-slate-900">
            PitchCraft <span className="font-normal text-slate-500">/ Debrief</span>
          </Link>
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => {
                setDeleteError(null);
                deleteDialogRef.current?.showModal();
              }}
              className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-medium text-rose-700 transition hover:bg-rose-100"
            >
              Delete Session
            </button>
            <Link
              href="/"
              className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-slate-800"
            >
              Next Customer →
            </Link>
          </div>
        </div>
      </nav>

      <main className="mx-auto max-w-5xl space-y-7 px-5 pt-8">
        {/* Outcome Hero */}
        <header className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-center gap-2.5">
            <span
              className={`rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-wide ${outcomeBadgeClass(
                report.outcome
              )}`}
            >
              {report.outcome.replace(/_/g, " ")}
            </span>
            <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-700">
              Archetype: <strong className="text-slate-900">{btc.customer_archetype_revealed}</strong>
            </span>
            <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs capitalize text-slate-600">
              {btc.convertibility_truth.replace(/_/g, " ")}
            </span>
            {sessionDetails?.product?.name && (
              <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-600">
                {sessionDetails.product.name}
              </span>
            )}
            {sessionDetails?.is_practice_branch && (
              <span className="rounded-full border border-sky-200 bg-sky-50 px-3 py-1 text-xs font-medium text-sky-700">
                Practice Branch · Turn #{sessionDetails.branch_from_turn_index ?? 0}
              </span>
            )}
            {(sessionDetails?.call_number ?? 1) > 1 && !sessionDetails?.is_practice_branch && (
              <span className="rounded-full border border-sky-200 bg-sky-50 px-3 py-1 text-xs font-medium text-sky-700">
                Follow-Up Call #{sessionDetails?.call_number}
              </span>
            )}
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-4">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
              Behind the Curtain &amp; Coaching Debrief
            </h1>
            <div className="flex flex-wrap items-center gap-2">
              {sessionDetails?.is_practice_branch && sessionDetails.parent_session_id && (
                <Link
                  href={`/debrief/${sessionDetails.parent_session_id}`}
                  className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
                >
                  Original Debrief
                </Link>
              )}
              <button
                type="button"
                disabled={launchingFollowUp || branchingTurn !== null}
                onClick={handleStartFollowUp}
                className="inline-flex items-center gap-2 rounded-xl border border-sky-300 bg-sky-50 px-4 py-2 text-xs font-semibold text-sky-900 transition hover:bg-sky-100 active:scale-[0.98] disabled:opacity-50"
              >
                {launchingFollowUp ? (
                  <>
                    <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-sky-300 border-t-sky-700" />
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
              className="mt-3 flex items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700"
            >
              <span>{actionError}</span>
              <button
                type="button"
                onClick={() => setActionError(null)}
                className="shrink-0 font-medium text-rose-600 hover:text-rose-900"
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
                  className="rounded-md border border-sky-200 bg-sky-50 px-2 py-0.5 font-mono text-[10px] text-sky-700"
                >
                  {flag.replace(/_/g, " ")}
                </span>
              ))}
            </div>
          )}
          {btc.unconvertible_reason && (
            <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
              <strong>Unconvertible Lead Truth:</strong> {btc.unconvertible_reason}
            </p>
          )}
          {/* Sarvam Mayura Native-Language Coaching Translator */}
          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-200 pt-4">
            <span className="text-[11px] font-medium text-slate-600">
              Study coaching in your language (Sarvam Mayura):
            </span>
            <select
              aria-label="Select debrief translation language"
              value={translateLang}
              onChange={(e) => setTranslateLang(e.target.value)}
              className="rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-900 outline-none focus:border-sky-500"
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
              className="rounded-lg border border-sky-300 bg-sky-50 px-3 py-1.5 text-xs font-semibold text-sky-900 transition hover:bg-sky-100 disabled:opacity-40"
            >
              {translating ? "Translating..." : "Translate"}
            </button>
            {translatedDebrief && (
              <button
                type="button"
                onClick={() => setShowTranslated((v) => !v)}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
              >
                {showTranslated ? "Show Original" : "Show Translated"}
              </button>
            )}
          </div>
        </header>

        {/* Achievements */}
        {report.earned_achievements.length > 0 && (
          <section className="animate-fade-up rounded-3xl border border-emerald-200 bg-emerald-50/70 p-5">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-emerald-700">
              Skill Achievements Earned
            </h2>
            <div className="grid gap-3 sm:grid-cols-2">
              {report.earned_achievements.map((ach) => (
                <div key={ach.id} className="rounded-2xl border border-emerald-200 bg-white p-4 shadow-sm">
                  <div className="text-sm font-bold text-slate-900">{ach.title}</div>
                  <p className="mt-1 text-xs leading-relaxed text-slate-600">{ach.reason}</p>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Methodology Scorecard */}
        {report.methodology_scorecard && (
          <section className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-base font-bold text-slate-900">Methodology Scorecard</h2>
                  <span className="rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-sky-700">
                    {report.methodology_scorecard.framework_summary}
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-600">
                  Deterministic stage-by-stage evaluation anchored in real transcript turns and hidden state deltas.
                </p>
              </div>
              <div className="flex items-center gap-3">
                <span
                  className={`animate-scale-in hidden -rotate-6 select-none rounded-lg border-2 px-2.5 py-1 font-mono text-[10px] font-black uppercase tracking-widest sm:inline-block ${
                    report.outcome === "purchased"
                      ? "border-emerald-500 bg-emerald-50 text-emerald-700"
                      : report.outcome === "disqualified_cleanly"
                      ? "border-sky-500 bg-sky-50 text-sky-700"
                      : report.outcome === "hung_up"
                      ? "border-rose-500 bg-rose-50 text-rose-700"
                      : report.methodology_scorecard.overall_score >= 72
                      ? "border-emerald-500 bg-emerald-50 text-emerald-700"
                      : "border-amber-500 bg-amber-50 text-amber-800"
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
                      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                      : report.methodology_scorecard.grade === "B"
                      ? "border-sky-200 bg-sky-50 text-sky-700"
                      : report.methodology_scorecard.grade === "C"
                      ? "border-amber-200 bg-amber-50 text-amber-800"
                      : "border-rose-200 bg-rose-50 text-rose-700"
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
                    ? "border-emerald-200 bg-emerald-50/60"
                    : stage.status === "partial"
                    ? "border-amber-200 bg-amber-50/60"
                    : "border-rose-200 bg-rose-50/60";
                const barTone =
                  stage.status === "strong"
                    ? "bg-emerald-600"
                    : stage.status === "partial"
                    ? "bg-amber-500"
                    : "bg-rose-600";
                return (
                  <div key={stage.key} className={`rounded-2xl border p-4 text-xs ${tone}`}>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <span className="inline-block rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-slate-700">
                          {stage.framework_tag}
                        </span>
                        <h3 className="mt-1.5 font-semibold text-slate-900">{stage.label}</h3>
                      </div>
                      <span className="font-mono text-sm font-bold text-slate-900">{stage.score}</span>
                    </div>
                    <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                      <div
                        className={`h-full rounded-full transition-all ${barTone}`}
                        style={{ width: `${Math.max(4, Math.min(100, stage.score))}%` }}
                      />
                    </div>
                    <p className="mt-2.5 leading-relaxed text-slate-700">{stage.evidence_summary}</p>
                    {stage.evidence_turn_indices && stage.evidence_turn_indices.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1">
                        {stage.evidence_turn_indices.map((ti) => (
                          <span
                            key={ti}
                            className="rounded border border-slate-200 bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-600"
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
          <section className="animate-fade-up flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200/90 bg-white px-4 py-3 text-[11px] shadow-sm">
            <span className="mr-1 font-semibold uppercase tracking-wider text-slate-600">
              Sarvam AI Stack Used
            </span>
            {report.sarvam_stack_used.map((badge) => (
              <span
                key={badge.key}
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-medium ${
                  badge.active
                    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                    : "border-slate-200 bg-slate-50 text-slate-500"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    badge.active ? "bg-emerald-600" : "bg-slate-400"
                  }`}
                />
                {badge.product}
              </span>
            ))}
          </section>
        )}

        {/* Expandable "Who Checked This" Pipeline Provenance */}
        <section className="animate-fade-up rounded-2xl border border-dashed border-slate-300 bg-white px-4 py-3 text-xs shadow-sm">
          <button
            type="button"
            aria-expanded={showProvenance}
            onClick={() => setShowProvenance((v) => !v)}
            className="flex w-full items-center justify-between gap-2 text-left text-slate-700 transition hover:text-slate-900"
          >
            <span className="flex items-center gap-2 font-semibold">
              <span className="text-[10px] text-rose-600">{showProvenance ? "▾" : "▸"}</span>
              Who Checked This
              <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[10px] font-normal text-slate-600">
                {(report.sarvam_stack_used || []).filter((b) => b.active).length} active checks
              </span>
            </span>
            <span className="text-[11px] text-slate-500">
              {showProvenance ? "Hide pipeline" : "View scoring provenance"}
            </span>
          </button>
          {showProvenance && (
            <div className="mt-3 grid gap-2 border-t border-slate-200 pt-3 sm:grid-cols-3">
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Deterministic Engine
                </div>
                <div className="mt-1 font-mono text-[11px] text-slate-800">
                  {sessionDetails?.turns.length ?? 0} turns · 6-stage rubric · 0 LLM-invented scores
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  In-Call RAG Audit
                </div>
                <div className="mt-1 font-mono text-[11px] text-slate-800">
                  {report.behind_the_curtain.rag_audit?.documents_shared ?? 0} docs ·{" "}
                  {report.behind_the_curtain.rag_audit?.confirmed_claims ?? 0} verified ·{" "}
                  {report.behind_the_curtain.rag_audit?.mismatched_claims ?? 0} flagged
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Hidden Truth Barrier
                </div>
                <div className="mt-1 font-mono text-[11px] text-emerald-700">
                  Anti-injection locked · Verbatim quote matched
                </div>
              </div>
            </div>
          )}
        </section>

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
          <section className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h2 className="text-base font-bold text-slate-900">Actionable Follow-Up &amp; Next Drill</h2>
                <p className="mt-1 text-xs text-slate-600">
                  Send a grounded post-call recap or launch a targeted rematch on your weakest skill.
                </p>
              </div>
              <button
                type="button"
                disabled={launchingDrill || launchingFollowUp || branchingTurn !== null}
                onClick={() => void handleStartRecommendedDrill()}
                className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-slate-800 disabled:opacity-50"
              >
                {launchingDrill ? "Launching Drill..." : "Practice Recommended Drill →"}
              </button>
            </div>

            <div className="mt-4 grid gap-5 lg:grid-cols-12">
              <div className="space-y-3 rounded-2xl border border-slate-200 bg-slate-50/70 p-4 text-xs lg:col-span-7">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div role="tablist" className="inline-flex rounded-xl border border-slate-200 bg-slate-100 p-1">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={recapTab === "whatsapp"}
                      onClick={() => setRecapTab("whatsapp")}
                      className={`rounded-lg px-3 py-1 text-[11px] font-semibold transition ${
                        recapTab === "whatsapp"
                          ? "bg-white text-emerald-700 shadow-sm"
                          : "text-slate-600 hover:text-slate-900"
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
                          ? "bg-white text-sky-700 shadow-sm"
                          : "text-slate-600 hover:text-slate-900"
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
                    className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 transition hover:bg-slate-100"
                  >
                    {copiedRecap ? "Copied ✓" : "Copy Recap"}
                  </button>
                </div>

                {recapTab === "whatsapp" ? (
                  <p className="whitespace-pre-wrap break-words rounded-xl border border-slate-200 bg-white p-3.5 leading-relaxed text-slate-800">
                    {report.followup_artifacts.whatsapp_recap}
                  </p>
                ) : (
                  <div className="space-y-2 rounded-xl border border-slate-200 bg-white p-3.5">
                    <div className="text-[11px] font-semibold text-sky-800">
                      Subject: {report.followup_artifacts.email_subject}
                    </div>
                    <p className="whitespace-pre-wrap break-words leading-relaxed text-slate-700">
                      {report.followup_artifacts.email_body}
                    </p>
                  </div>
                )}
              </div>

              <div className="flex flex-col justify-between rounded-2xl border border-sky-200 bg-sky-50/70 p-4 text-xs lg:col-span-5">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-sky-700">
                      Recommended Drill
                    </span>
                    <span className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[10px] capitalize text-slate-700">
                      {report.followup_artifacts.recommended_drill.difficulty}
                    </span>
                    <span className="rounded-full border border-sky-200 bg-white px-2 py-0.5 text-[10px] text-sky-700">
                      {report.followup_artifacts.recommended_drill.skill_label}
                    </span>
                  </div>
                  <h3 className="text-sm font-bold text-slate-900">
                    {report.followup_artifacts.recommended_drill.title}
                  </h3>
                  <p className="leading-relaxed text-slate-700">
                    {report.followup_artifacts.recommended_drill.goal_tip}
                  </p>
                </div>
                <div className="mt-3 border-t border-sky-200 pt-2.5 text-[11px] text-slate-600">
                  Target Persona:{" "}
                  <strong className="capitalize text-slate-900">
                    {report.followup_artifacts.recommended_drill.archetype_override.replace(/_/g, " ")}
                  </strong>
                </div>
              </div>
            </div>
          </section>
        )}

        {/* Behind the Curtain Truth Table */}
        <section className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-6 shadow-sm">
          <h2 className="text-base font-bold text-slate-900">Customer Claim vs. Hidden Reality</h2>
          <p className="mt-1 text-xs text-slate-600">
            What {prospectName} showed you on the call compared to their actual internal state.
          </p>

          <div
            tabIndex={0}
            role="region"
            aria-labelledby={truthCaptionId}
            className="truth-table-wrapper mt-4 overflow-hidden rounded-2xl border border-slate-200"
          >
            <table className="w-full text-left text-xs">
              <caption id={truthCaptionId} className="sr-only">
                Comparison of what the customer claimed versus hidden ground truth
              </caption>
              <thead className="bg-slate-50 text-[11px] uppercase tracking-wider text-slate-600">
                <tr>
                  <th className="p-3.5 font-semibold">Dimension</th>
                  <th className="p-3.5 font-semibold">What They Showed / Bluffed</th>
                  <th className="p-3.5 font-semibold">Actual Hidden Truth</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                <tr className="bg-white">
                  <th className="p-3.5 font-medium text-slate-900">Budget &amp; Willingness</th>
                  <td data-label="Customer Claim" className="p-3.5 font-medium text-amber-800">
                    {bud.what_customer_claimed_budget != null
                      ? `Claimed max ₹${bud.what_customer_claimed_budget.toLocaleString("en-IN")}`
                      : "Withheld exact budget"}
                  </td>
                  <td data-label="Actual Truth" className="p-3.5 font-mono font-medium text-emerald-700">
                    ₹{bud.initial_reservation_price.toLocaleString("en-IN")} → ₹
                    {bud.final_reservation_price.toLocaleString("en-IN")} (Cap ₹
                    {bud.actual_hard_budget_cap.toLocaleString("en-IN")})
                  </td>
                </tr>
                <tr className="bg-slate-50/40">
                  <th className="p-3.5 font-medium text-slate-900">Price Protection</th>
                  <td data-label="List Price" className="p-3.5 font-mono text-slate-700">
                    List: ₹{bud.product_list_price.toLocaleString("en-IN")}
                  </td>
                  <td data-label="Your Lowest Offer" className="p-3.5 text-slate-800">
                    {bud.lowest_price_you_offered != null
                      ? `Lowest offered: ₹${bud.lowest_price_you_offered.toLocaleString("en-IN")}`
                      : "Held full list price"}
                  </td>
                </tr>
                <tr className="bg-white">
                  <th className="p-3.5 font-medium text-slate-900">Competitor Comparison</th>
                  <td
                    data-label="Claimed Offer"
                    className={`p-3.5 ${
                      comp.competitor_mentioned_on_call === false ? "text-slate-500" : "font-medium text-amber-800"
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
                  <td data-label="Actual Offer" className="p-3.5 font-mono text-slate-800">
                    {comp.actual_competitor_price != null
                      ? `${comp.competitor_name || "Actual"}: ₹${comp.actual_competitor_price.toLocaleString("en-IN")}`
                      : "Not applicable / none"}
                  </td>
                </tr>
                <tr className="bg-slate-50/40">
                  <th className="p-3.5 font-medium text-slate-900">Decision Authority</th>
                  <td
                    data-label="Stated Authority"
                    className={`p-3.5 ${
                      auth.stakeholder_mentioned_on_call === false ? "text-slate-500" : "text-slate-700"
                    }`}
                  >
                    {auth.final_decision_maker === "self"
                      ? "Self (no stakeholder raised)"
                      : auth.stakeholder_mentioned_on_call === false
                      ? "Not brought up on call"
                      : `Mentioned: ${auth.final_decision_maker}`}
                  </td>
                  <td data-label="Authority Truth" className="p-3.5 text-slate-800">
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
          <section className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-bold text-slate-900">Persona Backstory &amp; Self-Memory</h2>
                <p className="mt-1 text-xs text-slate-600">
                  The private life context {prospectFirstName} stayed consistent with throughout the call.
                </p>
              </div>
              <span className="rounded-full border border-sky-200 bg-sky-50 px-3 py-1 text-[11px] font-medium text-sky-700">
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
                    className="rounded-2xl border border-slate-200 bg-slate-50 p-3.5 text-xs"
                  >
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                      {item.label}
                    </div>
                    <p className="mt-1 break-words leading-relaxed text-slate-800">{item.value}</p>
                  </div>
                ))}
            </div>

            {selfMemory.personal_facts_disclosed && selfMemory.personal_facts_disclosed.length > 0 && (
              <div className="mt-4 rounded-2xl border border-sky-200 bg-sky-50/70 p-3.5 text-xs">
                <div className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-sky-700">
                  Personal Facts Disclosed Aloud on Call
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {selfMemory.personal_facts_disclosed.map((fact, idx) => (
                    <span
                      key={idx}
                      className="rounded-lg border border-sky-200 bg-white px-2.5 py-1 text-[11px] text-slate-800"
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
          <section className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-6 shadow-sm">
            <h2 className="text-base font-bold text-slate-900">Customer Psychology Trajectory</h2>
            <p className="mt-1 mb-4 text-xs text-slate-600">
              How {prospectFirstName}&apos;s hidden trust, patience, and perceived value shifted across each turn.
            </p>
            <TrajectoryChart points={trajectory} />
          </section>
        )}

        {/* Hidden Misconceptions Audit */}
        {misc && misc.initial_misconceptions.length > 0 && (
          <section className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-bold text-slate-900">Hidden Misconceptions Audit</h2>
                <p className="mt-1 text-xs text-slate-600">
                  Skeptical beliefs the prospect held entering the call — and which ones you overcame.
                </p>
              </div>
              <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 font-mono text-[11px] text-slate-700">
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
                        ? "border-emerald-200 bg-emerald-50/70"
                        : "border-amber-200 bg-amber-50/70"
                    }`}
                  >
                    <span
                      className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold ${
                        resolved
                          ? "bg-emerald-600 text-white"
                          : "bg-amber-500 text-white"
                      }`}
                    >
                      {resolved ? "✓" : "!"}
                    </span>
                    <div className="min-w-0">
                      <div
                        className={`text-[10px] font-semibold uppercase tracking-wider ${
                          resolved ? "text-emerald-700" : "text-amber-800"
                        }`}
                      >
                        {resolved ? "Resolved by You" : "Left Unresolved"}
                      </div>
                      <p className="mt-1 break-words leading-relaxed text-slate-800">{belief}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {/* RAG Groundedness Audit */}
        {btc.rag_audit && btc.rag_audit.documents_shared > 0 && (
          <section className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-bold text-slate-900">RAG Groundedness Audit</h2>
                <p className="mt-1 text-xs text-slate-600">
                  Cross-check of spoken product/pricing/SLA claims against documents you shared mid-call.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-slate-700">
                  {btc.rag_audit.documents_shared} doc{btc.rag_audit.documents_shared === 1 ? "" : "s"}
                </span>
                <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-emerald-700">
                  {btc.rag_audit.confirmed_claims} confirmed
                </span>
                <span className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-amber-800">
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
                        ? "border-emerald-200 bg-emerald-50/60"
                        : ev.status === "mismatch"
                        ? "border-amber-200 bg-amber-50/60"
                        : "border-sky-200 bg-sky-50/60"
                    }`}
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded border border-slate-200 bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-700">
                        Turn #{ev.turn_index}
                      </span>
                      <span
                        className={`text-[11px] font-semibold uppercase tracking-wider ${
                          ev.status === "confirmed"
                            ? "text-emerald-700"
                            : ev.status === "mismatch"
                            ? "text-amber-800"
                            : "text-sky-700"
                        }`}
                      >
                        {ev.status === "confirmed"
                          ? "Confirmed ✓"
                          : ev.status === "mismatch"
                          ? "Mismatch ⚠"
                          : "Referenced"}
                      </span>
                    </div>
                    {ev.summary && <p className="mt-1.5 text-slate-800">{ev.summary}</p>}
                    {ev.citations && ev.citations.length > 0 && (
                      <div className="mt-2 grid gap-2 sm:grid-cols-2">
                        {ev.citations.map((cit, cIdx) => (
                          <div
                            key={`${cit.filename}-${cit.chunk_idx}-${cIdx}`}
                            className="rounded-xl border border-slate-200 bg-white p-2.5 text-[11px]"
                          >
                            <div className="flex items-center justify-between gap-2 font-mono text-[10px] text-slate-500">
                              <span className="font-semibold text-slate-900">{cit.metric.replace(/_/g, " ")}</span>
                              <span>
                                {cit.filename} #{cit.chunk_idx}
                              </span>
                            </div>
                            <div className="mt-1 text-slate-700">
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
              <p className="mt-3 text-xs text-slate-600">
                Documents were uploaded and indexed for buyer context during this call.
              </p>
            )}
          </section>
        )}

        {/* Strengths & Mistakes */}
        <div className="grid gap-6 md:grid-cols-2">
          <section className="animate-fade-up space-y-3 rounded-3xl border border-slate-200/90 bg-white p-5 shadow-sm">
            <h2 className="text-sm font-bold text-emerald-700">
              What You Did Well {showTranslated && translatedDebrief ? `(${translatedDebrief.target_language_code})` : ""}
            </h2>
            {report.what_went_well.length === 0 ? (
              <p className="text-xs text-slate-600">
                Complete a longer discovery and pitch exchange to unlock specific strength highlights.
              </p>
            ) : (
              (showTranslated && translatedDebrief?.what_went_well?.length
                ? translatedDebrief.what_went_well
                : report.what_went_well
              ).map((item, i) => (
                <div key={i} className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50/70 p-4 text-xs">
                  <span className="font-mono text-[10px] text-slate-500">Turn #{item.turn_index}</span>
                  <blockquote className="break-words border-l-2 border-emerald-600 pl-3 italic text-slate-800">
                    &ldquo;{item.quote}&rdquo;
                  </blockquote>
                  <p className="break-words leading-relaxed text-slate-600">{item.insight}</p>
                </div>
              ))
            )}
          </section>

          <section className="animate-fade-up space-y-3 rounded-3xl border border-slate-200/90 bg-white p-5 shadow-sm">
            <h2 className="text-sm font-bold text-rose-700">
              Mistakes &amp; Missed Opportunities {showTranslated && translatedDebrief ? `(${translatedDebrief.target_language_code})` : ""}
            </h2>
            {report.mistakes_and_missed_opportunities.length === 0 ? (
              <p className="text-xs text-slate-600">No major mistakes flagged in this session.</p>
            ) : (
              (showTranslated && translatedDebrief?.mistakes_and_missed_opportunities?.length
                ? translatedDebrief.mistakes_and_missed_opportunities
                : report.mistakes_and_missed_opportunities
              ).map((m, i) => (
                <div key={i} className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50/70 p-4 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => jumpToTranscriptTurn(m.turn_index)}
                      title="Jump to this turn in the transcript"
                      className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 font-mono text-[10px] font-bold text-rose-700 transition hover:bg-rose-100"
                    >
                      <span className="flex h-4 w-4 items-center justify-center rounded-full bg-rose-600 text-[9px] text-white">
                        {i + 1}
                      </span>
                      Turn #{m.turn_index} ↗
                    </button>
                  </div>
                  <blockquote className="break-words border-l-2 border-rose-600 pl-3 italic text-slate-800">
                    &ldquo;{m.quote}&rdquo;
                  </blockquote>
                  <p className="break-words leading-relaxed text-slate-600">
                    {m.what_went_wrong || m.insight}
                  </p>
                </div>
              ))
            )}
          </section>
        </div>

        {/* Better Rewrites */}
        <section className="animate-fade-up space-y-3 rounded-3xl border border-slate-200/90 bg-white p-6 shadow-sm">
          <h2 className="text-sm font-bold text-slate-900">
            What You Could Have Said Instead {showTranslated && translatedDebrief ? `(${translatedDebrief.target_language_code})` : ""}
          </h2>
          {report.what_to_say_instead.length === 0 ? (
            <p className="text-xs text-slate-600">Try Hard mode to unlock deeper objection-handling rewrites.</p>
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
                        ? "border-emerald-200 bg-emerald-50/60"
                        : "border-slate-200 bg-slate-50/60"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => jumpToTranscriptTurn(alt.turn_index)}
                        className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 font-mono text-[10px] font-bold text-rose-700 transition hover:bg-rose-100"
                      >
                        <span className="flex h-4 w-4 items-center justify-center rounded-full bg-rose-600 text-[9px] text-white">
                          {i + 1}
                        </span>
                        Turn #{alt.turn_index} ↗
                      </button>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => speakBetterLine(alt.better_response)}
                          className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[10px] font-semibold text-slate-700 transition hover:bg-slate-100"
                        >
                          Hear It
                        </button>
                        <button
                          type="button"
                          aria-pressed={practiced}
                          onClick={() => togglePracticedFix(i)}
                          className={`rounded-lg border px-2.5 py-1 text-[10px] font-semibold transition ${
                            practiced
                              ? "border-emerald-300 bg-emerald-100 text-emerald-800"
                              : "border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100"
                          }`}
                        >
                          {practiced ? "✓ Practiced" : "Mark Practiced"}
                        </button>
                      </div>
                    </div>
                    <div className="break-words text-slate-600">
                      Instead of:{" "}
                      <span className="relative inline italic transition">
                        <span className={practiced ? "text-rose-700/80" : "text-slate-800"}>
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
                              stroke="#e11d48"
                              strokeWidth="2"
                              strokeLinecap="round"
                              className="animate-draw-strike"
                            />
                          </svg>
                        )}
                      </span>
                    </div>
                    <div
                      className={`break-words rounded-xl border p-3.5 text-slate-900 transition ${
                        practiced
                          ? "border-emerald-200 bg-white"
                          : "border-sky-200 bg-sky-50/70"
                      }`}
                    >
                      <strong className={practiced ? "text-emerald-700" : "text-sky-800"}>
                        Try saying:
                      </strong>{" "}
                      &ldquo;{alt.better_response}&rdquo;
                    </div>
                    <p className="break-words leading-relaxed text-slate-600">
                      <strong className="text-slate-800">Why it works:</strong> {alt.why_it_works}
                    </p>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Full Transcript Review */}
        {sessionDetails && sessionDetails.turns.length > 0 && (
          <section className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-bold text-slate-900">Full Call Transcript</h2>
                <p className="mt-0.5 text-xs text-slate-600">
                  Review all {sessionDetails.turns.length} turns alongside turn numbers referenced in your coaching report.
                </p>
              </div>
              <button
                type="button"
                aria-expanded={showTranscript}
                onClick={() => setShowTranscript((v) => !v)}
                className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
              >
                {showTranscript ? "Hide Transcript" : "Show Full Transcript"}
              </button>
            </div>

            {showTranscript && (
              <div className="mt-4 space-y-3 border-t border-slate-200 pt-4">
                {sessionDetails.turns.map((turn) => {
                  const isRep = turn.speaker === "trainee";
                  const isBranchingThis = branchingTurn === turn.turn_index;
                  return (
                    <div
                      id={`debrief-turn-${turn.turn_index}`}
                      key={`${turn.turn_index}-${turn.speaker}`}
                      className={`rounded-2xl border p-3.5 text-xs transition-all duration-300 ${
                        spotlightTurn === turn.turn_index
                          ? "border-rose-400 bg-rose-50 ring-2 ring-rose-300"
                          : isRep
                          ? "border-slate-800 bg-slate-900 text-white shadow-sm"
                          : "border-slate-200 bg-slate-100/90 text-slate-900"
                      }`}
                    >
                      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                              isRep && spotlightTurn !== turn.turn_index
                                ? "bg-white/10 text-slate-300"
                                : "border border-slate-200 bg-white text-slate-600"
                            }`}
                          >
                            Turn #{turn.turn_index}
                          </span>
                          <span
                            className={`font-semibold ${
                              isRep && spotlightTurn !== turn.turn_index
                                ? "text-sky-300"
                                : "text-slate-900"
                            }`}
                          >
                            {isRep ? "You" : prospectFirstName}
                          </span>
                          {isRep && turn.doc_verification_status && (
                            <span
                              className={`rounded-md border px-1.5 py-0.5 text-[10px] font-medium ${
                                turn.doc_verification_status === "confirmed"
                                  ? "border-emerald-300 bg-emerald-50 text-emerald-700"
                                  : turn.doc_verification_status === "mismatch"
                                  ? "border-amber-300 bg-amber-50 text-amber-800"
                                  : "border-sky-300 bg-sky-50 text-sky-700"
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
                                className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] ${
                                  spotlightTurn !== turn.turn_index
                                    ? "border-slate-700 bg-slate-800 text-sky-300"
                                    : "border-sky-200 bg-sky-50 text-sky-700"
                                }`}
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
                          className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[10px] font-semibold transition disabled:opacity-40 ${
                            isRep && spotlightTurn !== turn.turn_index
                              ? "border-slate-700 bg-slate-800 text-sky-300 hover:bg-slate-700"
                              : "border-sky-200 bg-white text-sky-700 hover:bg-sky-50"
                          }`}
                        >
                          {isBranchingThis ? "Branching..." : "Retry from here"}
                        </button>
                      </div>
                      <p
                        className={`whitespace-pre-wrap break-words leading-relaxed ${
                          isRep && spotlightTurn !== turn.turn_index ? "text-slate-100" : "text-slate-800"
                        }`}
                      >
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
          <div className="animate-slide-up sticky bottom-0 z-20 border-t border-slate-200 bg-white/95 px-5 py-3 backdrop-blur-md">
            <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 text-xs">
              <div className="flex flex-wrap items-center gap-3">
                <span className="font-semibold text-slate-900">
                  {doneFixes}/{totalFixes} fixes practiced
                </span>
                {report.methodology_scorecard && (
                  <span className="font-mono text-slate-600">
                    Projected Score:{" "}
                    <span className={doneFixes > 0 ? "text-rose-600 line-through" : "text-slate-800"}>
                      {baseScore}
                    </span>
                    {doneFixes > 0 && (
                      <span className="ml-1.5 font-bold text-emerald-700">{projected}/100</span>
                    )}
                  </span>
                )}
              </div>
              {report.followup_artifacts && (
                <button
                  type="button"
                  disabled={launchingDrill}
                  onClick={() => void handleStartRecommendedDrill()}
                  className="rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-rose-700 disabled:opacity-50"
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
        className="m-auto w-[calc(100%-2rem)] max-w-md rounded-3xl border border-slate-200 bg-white p-6 text-slate-900 shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3">
          <h2 id={deleteTitleId} className="text-lg font-bold text-slate-900">
            Delete This Session Permanently?
          </h2>
          <button
            type="button"
            aria-label="Close modal"
            disabled={deleting}
            onClick={() => deleteDialogRef.current?.close()}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 disabled:opacity-40"
          >
            ✕
          </button>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-600">
          This immediately removes the transcript, state snapshots, and coaching report from your local database.
        </p>
        {deleteError && (
          <div
            role="alert"
            className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700"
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
            className="rounded-xl border border-slate-200 bg-white px-4 py-2 font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={deleting}
            onClick={handleConfirmDelete}
            className="rounded-xl bg-rose-600 px-4 py-2 font-semibold text-white transition hover:bg-rose-700 disabled:opacity-50"
          >
            {deleting ? "Deleting..." : "Delete Permanently"}
          </button>
        </div>
      </dialog>
    </div>
  );
}
