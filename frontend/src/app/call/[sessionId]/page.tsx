"use client";

import { use, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  API_BASE,
  LeadCard,
  PinnedVoice,
  RelationshipMemoryEntry,
  SessionTurnRecord,
  endSession,
  extractApiError,
  fetchSessionState,
} from "@/lib/api";
import { AudioPlayerQueue, BrowserSpeechHandle, startBrowserSpeechCapture } from "@/lib/audio-recorder";

type TurnItem = SessionTurnRecord;

interface BootPayload {
  session_id: string;
  lead_card: LeadCard;
  pinned_voice: PinnedVoice;
  product: {
    name: string;
    selling_price: number;
    short_description: string;
  };
  opening_turn?: TurnItem & {
    audio_base64?: string | null;
    audio_mime_type?: string;
    use_browser_speech_fallback?: boolean;
  };
  turns?: TurnItem[];
  live_mood_indicator?: string;
  is_practice_branch?: boolean;
  parent_session_id?: string | null;
  branch_from_turn_index?: number | null;
  call_number?: number;
  days_elapsed?: number | null;
  relationship_memory?: RelationshipMemoryEntry[];
  self_memory_active?: boolean;
}

function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60)
    .toString()
    .padStart(2, "0");
  const s = (sec % 60).toString().padStart(2, "0");
  return `${m}:${s}`;
}

function getInitials(name?: string): string {
  if (!name) return "AI";
  return name
    .split(" ")
    .slice(0, 2)
    .map((p) => p[0])
    .join("")
    .toUpperCase();
}

function getMoodStyle(mood: string): string {
  const m = mood.toLowerCase();
  if (m.includes("convinced") || m.includes("engaged") || m.includes("appreciative")) {
    return "border-emerald-500/30 bg-emerald-500/10 text-emerald-300";
  }
  if (m.includes("irritated") || m.includes("impatient") || m.includes("hanging") || m.includes("suspicious")) {
    return "border-rose-500/30 bg-rose-500/10 text-rose-300";
  }
  if (m.includes("interested")) {
    return "border-sky-500/30 bg-sky-500/10 text-sky-300";
  }
  return "border-white/[0.1] bg-white/[0.04] text-zinc-300";
}

export default function LiveCallPage({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = use(params);
  const router = useRouter();

  const playerRef = useRef<AudioPlayerQueue>(new AudioPlayerQueue());
  const playVoiceGenRef = useRef<number>(0);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const browserSpeechRef = useRef<BrowserSpeechHandle | null>(null);
  const interruptedThisTurnRef = useRef<boolean>(false);
  const isRecordingRef = useRef<boolean>(false);
  const pttReleasedEarlyRef = useRef<boolean>(false);
  const processingTurnRef = useRef<boolean>(false);
  const endingCallRef = useRef<boolean>(false);
  const bootCacheRef = useRef<{ sessionId: string; payload: BootPayload } | null>(null);
  const transcriptEndRef = useRef<HTMLDivElement>(null);

  const [loadingSession, setLoadingSession] = useState<boolean>(true);
  const [leadCard, setLeadCard] = useState<LeadCard | null>(null);
  const [pinnedVoice, setPinnedVoice] = useState<PinnedVoice | null>(null);
  const [productInfo, setProductInfo] = useState<{
    name: string;
    selling_price: number;
    short_description: string;
  } | null>(null);
  const [turns, setTurns] = useState<TurnItem[]>([]);
  const [liveMood, setLiveMood] = useState<string>("guarded");
  const [callEnded, setCallEnded] = useState<boolean>(false);
  const [callOutcome, setCallOutcome] = useState<string>("in_progress");
  const [elapsedSec, setElapsedSec] = useState<number>(0);

  // Phase 2 metadata: Follow-up memory, Practice branch, Persona self-memory
  const [isPracticeBranch, setIsPracticeBranch] = useState<boolean>(false);
  const [parentSessionId, setParentSessionId] = useState<string | null>(null);
  const [branchFromTurnIndex, setBranchFromTurnIndex] = useState<number | null>(null);
  const [callNumber, setCallNumber] = useState<number>(1);
  const [daysElapsed, setDaysElapsed] = useState<number | null>(null);
  const [relationshipMemory, setRelationshipMemory] = useState<RelationshipMemoryEntry[]>([]);
  const [selfMemoryActive, setSelfMemoryActive] = useState<boolean>(false);

  const [micMode, setMicMode] = useState<"ptt" | "toggle">("ptt");
  const [sttCaptureMode, setSttCaptureMode] = useState<"browser_free" | "server_audio">("browser_free");
  const [silentDevVoice, setSilentDevVoice] = useState<boolean>(false);

  const [isRecording, setIsRecording] = useState<boolean>(false);
  const [isAiSpeaking, setIsAiSpeaking] = useState<boolean>(false);
  const [liveDraft, setLiveDraft] = useState<string>("");
  const [textInput, setTextInput] = useState<string>("");
  const [processingTurn, setProcessingTurn] = useState<boolean>(false);
  const [endingCall, setEndingCall] = useState<boolean>(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [llmFallbackActive, setLlmFallbackActive] = useState<boolean>(false);
  const [showSidebarMobile, setShowSidebarMobile] = useState<boolean>(false);

  const stopVoicePlayback = useCallback(() => {
    playVoiceGenRef.current += 1;
    playerRef.current.stop();
    setIsAiSpeaking(false);
  }, []);

  const playVoice = useCallback(
    async (opts: {
      text: string;
      audioBase64?: string | null;
      mimeType?: string;
      useBrowserFallback?: boolean;
      languageCode?: string;
    }) => {
      const myGen = ++playVoiceGenRef.current;
      setIsAiSpeaking(true);
      try {
        await playerRef.current.playCustomerVoice(opts);
      } finally {
        if (playVoiceGenRef.current === myGen) {
          setIsAiSpeaking(false);
        }
      }
    },
    []
  );

  // Live call duration timer
  useEffect(() => {
    if (callEnded || loadingSession) return;
    const id = window.setInterval(() => setElapsedSec((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [callEnded, loadingSession]);

  // Hydrate call from sessionStorage (StrictMode-safe) or backend API
  useEffect(() => {
    let cancelled = false;

    const getCachedBoot = (): BootPayload | null => {
      if (bootCacheRef.current && bootCacheRef.current.sessionId === sessionId) {
        return bootCacheRef.current.payload;
      }
      try {
        const bootRaw = sessionStorage.getItem(`session_boot_${sessionId}`);
        if (bootRaw) {
          sessionStorage.removeItem(`session_boot_${sessionId}`);
          const parsed = JSON.parse(bootRaw) as BootPayload;
          if (parsed && parsed.lead_card && (parsed.opening_turn || Array.isArray(parsed.turns))) {
            bootCacheRef.current = { sessionId, payload: parsed };
            return parsed;
          }
        }
      } catch {
        // Corrupted or blocked sessionStorage; fall through to API fetch
      }
      return null;
    };

    const boot = getCachedBoot();
    if (boot) {
      setLeadCard(boot.lead_card);
      setPinnedVoice(boot.pinned_voice);
      setProductInfo(boot.product);
      setIsPracticeBranch(Boolean(boot.is_practice_branch));
      setParentSessionId(boot.parent_session_id ?? null);
      setBranchFromTurnIndex(boot.branch_from_turn_index ?? null);
      setCallNumber(boot.call_number ?? 1);
      setDaysElapsed(boot.days_elapsed ?? null);
      setRelationshipMemory(boot.relationship_memory ?? []);
      setSelfMemoryActive(Boolean(boot.self_memory_active));
      if (boot.live_mood_indicator) {
        setLiveMood(boot.live_mood_indicator);
      }

      if (boot.opening_turn) {
        setTurns([boot.opening_turn]);
        if (
          boot.pinned_voice?.provider === "browser_fallback" ||
          boot.opening_turn.use_browser_speech_fallback
        ) {
          setSilentDevVoice(true);
        }
        setLoadingSession(false);
        void playVoice({
          text: boot.opening_turn.transcript,
          audioBase64: boot.opening_turn.audio_base64,
          mimeType: boot.opening_turn.audio_mime_type,
          useBrowserFallback: boot.opening_turn.use_browser_speech_fallback,
          languageCode: boot.pinned_voice?.language_code,
        });
      } else {
        setTurns(boot.turns || []);
        if (boot.pinned_voice?.provider === "browser_fallback") {
          setSilentDevVoice(true);
        }
        setLoadingSession(false);
      }
      return () => {
        cancelled = true;
        stopVoicePlayback();
      };
    }

    setLoadingSession(true);
    fetchSessionState(sessionId)
      .then((data) => {
        if (cancelled) return;
        setLeadCard(data.lead_card);
        setPinnedVoice(data.pinned_voice);
        setProductInfo(data.product);
        setTurns(data.turns || []);
        setLiveMood(data.live_mood_indicator || "guarded");
        setIsPracticeBranch(Boolean(data.is_practice_branch));
        setParentSessionId(data.parent_session_id ?? null);
        setBranchFromTurnIndex(data.branch_from_turn_index ?? null);
        setCallNumber(data.call_number ?? 1);
        setDaysElapsed(data.days_elapsed ?? null);
        setRelationshipMemory(data.relationship_memory ?? []);
        setSelfMemoryActive(Boolean(data.self_memory_active));
        if (data.pinned_voice?.provider === "browser_fallback") {
          setSilentDevVoice(true);
        }
        if (data.status === "completed") {
          setCallEnded(true);
          setCallOutcome(data.final_outcome);
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setErrorBanner(e instanceof Error ? e.message : "Failed to load call session");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingSession(false);
      });

    return () => {
      cancelled = true;
      stopVoicePlayback();
    };
  }, [sessionId, playVoice, stopVoicePlayback]);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns, liveDraft, processingTurn]);

  const submitTurnToBackend = useCallback(
    async (opts: { transcript?: string; audioBlob?: Blob; interrupted?: boolean }): Promise<boolean> => {
      if (processingTurnRef.current || callEnded) return false;
      processingTurnRef.current = true;
      setProcessingTurn(true);
      setErrorBanner(null);

      try {
        const form = new FormData();
        if (opts.transcript) form.append("transcript", opts.transcript);
        if (opts.audioBlob) form.append("audio_file", opts.audioBlob, "utterance.webm");
        form.append("interrupted_customer", opts.interrupted ? "true" : "false");
        const forceSilent = silentDevVoice || pinnedVoice?.provider === "browser_fallback";
        form.append("silent_dev", forceSilent ? "true" : "false");

        const res = await fetch(`${API_BASE}/api/sessions/${sessionId}/turn`, {
          method: "POST",
          body: form,
        });
        if (!res.ok) {
          throw new Error(await extractApiError(res, "Turn failed"));
        }
        const data = await res.json();
        const turnProvider: string | undefined =
          data.llm_provider ?? data.customer_turn?.llm_provider;
        const turnIsFallback = Boolean(
          data.is_fallback ??
            data.customer_turn?.is_fallback ??
            turnProvider === "local_rule_fallback"
        );
        setLlmFallbackActive(turnIsFallback);

        setTurns((prev) => [
          ...prev,
          {
            turn_index: data.trainee_turn.turn_index,
            speaker: "trainee",
            transcript: data.trainee_turn.transcript,
            detected_price_offer: data.trainee_turn.detected_price_offer,
            stt_latency_ms: data.trainee_turn.stt_latency_ms,
          },
          {
            turn_index: data.customer_turn.turn_index,
            speaker: "customer",
            transcript: data.customer_turn.transcript,
            llm_latency_ms: data.customer_turn.llm_latency_ms,
            tts_latency_ms: data.customer_turn.tts_latency_ms,
            llm_provider: turnProvider,
            is_fallback: turnIsFallback,
          },
        ]);
        setLiveMood(data.live_mood_indicator || "guarded");

        if (data.call_ended) {
          setCallEnded(true);
          setCallOutcome(data.outcome || "completed");
        }

        // Release lock immediately so user can interrupt or speak next turn naturally
        processingTurnRef.current = false;
        setProcessingTurn(false);
        setLiveDraft("");

        void playVoice({
          text: data.customer_turn.transcript,
          audioBase64: data.customer_turn.audio_base64,
          mimeType: data.customer_turn.audio_mime_type,
          useBrowserFallback: data.customer_turn.use_browser_speech_fallback,
          languageCode: pinnedVoice?.language_code,
        });
        return true;
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : "Error sending turn — check backend connection.");
        return false;
      } finally {
        processingTurnRef.current = false;
        setProcessingTurn(false);
        setLiveDraft("");
      }
    },
    [callEnded, pinnedVoice?.language_code, pinnedVoice?.provider, playVoice, sessionId, silentDevVoice]
  );

  const stopMicCapture = useCallback(() => {
    pttReleasedEarlyRef.current = true;
    if (!isRecordingRef.current) return;
    if (browserSpeechRef.current) {
      const handle = browserSpeechRef.current;
      browserSpeechRef.current = null;
      isRecordingRef.current = false;
      setIsRecording(false);
      handle.stop();
      return;
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      isRecordingRef.current = false;
      setIsRecording(false);
      mediaRecorderRef.current.stop();
      return;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
    isRecordingRef.current = false;
    setIsRecording(false);
  }, []);

  // Ensure mic streams & recognition stop cleanly on unmount or call end
  useEffect(() => {
    return () => {
      if (browserSpeechRef.current) {
        const h = browserSpeechRef.current;
        browserSpeechRef.current = null;
        h.stop();
      }
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
        mediaRecorderRef.current.onstop = null;
        mediaRecorderRef.current.stop();
      }
      if (mediaStreamRef.current) {
        mediaStreamRef.current.getTracks().forEach((t) => t.stop());
        mediaStreamRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (callEnded) {
      stopMicCapture();
    }
  }, [callEnded, stopMicCapture]);

  const startMicCapture = useCallback(async () => {
    if (isRecordingRef.current || processingTurnRef.current || callEnded || loadingSession) return;
    setErrorBanner(null);
    pttReleasedEarlyRef.current = false;

    const wasPlaying = playerRef.current.isPlaying();
    interruptedThisTurnRef.current = wasPlaying;
    if (wasPlaying) {
      stopVoicePlayback();
    }

    if (sttCaptureMode === "browser_free") {
      const handle = startBrowserSpeechCapture(
        leadCard?.preferred_language || "hinglish",
        (interim) => setLiveDraft(interim),
        (finalText) => {
          isRecordingRef.current = false;
          browserSpeechRef.current = null;
          setIsRecording(false);
          setLiveDraft("");
          if (finalText.trim()) {
            void submitTurnToBackend({
              transcript: finalText.trim(),
              interrupted: interruptedThisTurnRef.current,
            });
          } else {
            setErrorBanner("Didn't catch any speech — hold while speaking, switch to Tap mode, or type below.");
          }
        },
        (errMsg) => {
          setErrorBanner(errMsg);
          isRecordingRef.current = false;
          browserSpeechRef.current = null;
          setIsRecording(false);
          setLiveDraft("");
        }
      );
      if (handle) {
        browserSpeechRef.current = handle;
        isRecordingRef.current = true;
        setIsRecording(true);
        if (pttReleasedEarlyRef.current) {
          stopMicCapture();
        }
      }
      return;
    }

    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setErrorBanner("Audio recording is not supported in this browser. Type your reply below instead.");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (pttReleasedEarlyRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      mediaStreamRef.current = stream;
      const recorder = new MediaRecorder(stream);
      audioChunksRef.current = [];
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) audioChunksRef.current.push(e.data);
      };
      recorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        if (mediaStreamRef.current === stream) mediaStreamRef.current = null;
        const blob = new Blob(audioChunksRef.current, { type: recorder.mimeType || "audio/webm" });
        isRecordingRef.current = false;
        mediaRecorderRef.current = null;
        setIsRecording(false);
        if (blob.size > 400) {
          void submitTurnToBackend({
            audioBlob: blob,
            interrupted: interruptedThisTurnRef.current,
          });
        } else {
          setErrorBanner("Recording was too short — hold a bit longer while speaking.");
        }
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
      isRecordingRef.current = true;
      setIsRecording(true);
    } catch {
      isRecordingRef.current = false;
      setIsRecording(false);
      setErrorBanner("Microphone permission denied or unavailable. Check browser permissions or type below.");
    }
  }, [callEnded, leadCard?.preferred_language, loadingSession, stopMicCapture, stopVoicePlayback, sttCaptureMode, submitTurnToBackend]);

  // Hold Spacebar for Push-to-Talk + safe cleanup on window blur / Escape for mobile drawer
  useEffect(() => {
    const isInteractiveEl = (target: EventTarget | null) => {
      const el = target as HTMLElement | null;
      if (!el) return false;
      const tag = el.tagName;
      return (
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        tag === "SELECT" ||
        tag === "BUTTON" ||
        tag === "A" ||
        el.isContentEditable
      );
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && showSidebarMobile) {
        setShowSidebarMobile(false);
        return;
      }
      if (e.code !== "Space" || e.repeat) return;
      if (isInteractiveEl(e.target)) return;
      if (micMode === "ptt") {
        e.preventDefault();
        void startMicCapture();
      }
    };
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.code !== "Space") return;
      if (isInteractiveEl(e.target) && !isRecordingRef.current) return;
      if (micMode === "ptt") {
        e.preventDefault();
        stopMicCapture();
      }
    };
    const onBlur = () => {
      if (isRecordingRef.current) {
        stopMicCapture();
      }
    };

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onBlur);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onBlur);
    };
  }, [micMode, showSidebarMobile, startMicCapture, stopMicCapture]);

  async function handleTextSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = textInput.trim();
    if (!trimmed || processingTurnRef.current || callEnded) return;
    const wasPlaying = playerRef.current.isPlaying();
    if (wasPlaying) {
      stopVoicePlayback();
    }
    setTextInput("");
    const ok = await submitTurnToBackend({ transcript: trimmed, interrupted: wasPlaying });
    if (!ok) {
      // Restore draft so user does not lose their typed pitch on network/backend error
      setTextInput((current) => current || trimmed);
    }
  }

  async function handleEndAndDebrief() {
    if (endingCallRef.current) return;
    endingCallRef.current = true;
    setEndingCall(true);
    setErrorBanner(null);
    stopMicCapture();
    stopVoicePlayback();
    try {
      await endSession(sessionId);
      router.push(`/debrief/${sessionId}`);
    } catch (err) {
      setErrorBanner(
        err instanceof Error
          ? `Could not generate debrief: ${err.message}`
          : "Could not end call and build debrief. Please retry."
      );
      endingCallRef.current = false;
      setEndingCall(false);
    }
  }

  const firstName = leadCard?.full_name?.split(" ")[0] || "Prospect";
  const isPinnedBrowserVoice = pinnedVoice?.provider === "browser_fallback";

  return (
    <div className="flex h-[100dvh] flex-col overflow-hidden bg-[#090a0f]">
      {/* Slim Top Call Bar */}
      <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-white/[0.06] bg-[#0d0e15]/90 px-4 backdrop-blur-xl sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            href="/"
            aria-label="Back to Home"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-white/[0.08] bg-white/[0.03] text-zinc-400 transition hover:bg-white/[0.08] hover:text-white"
            title="Back to Home"
          >
            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M15 18l-6-6 6-6" />
            </svg>
          </Link>

          <div className="flex min-w-0 items-center gap-2.5">
            <span
              className={`h-2 w-2 shrink-0 rounded-full ${
                callEnded ? "bg-rose-500" : "animate-pulse bg-emerald-400"
              }`}
            />
            <span className="truncate text-sm font-semibold text-white">
              {leadCard?.full_name || "Connecting..."}
            </span>
            <span className="hidden rounded-md bg-white/[0.05] px-2 py-0.5 font-mono text-[11px] text-zinc-400 sm:inline-block">
              {formatDuration(elapsedSec)}
            </span>
            <span
              className={`hidden rounded-full border px-2.5 py-0.5 text-[11px] font-medium capitalize sm:inline-block ${getMoodStyle(
                liveMood
              )}`}
            >
              {liveMood}
            </span>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            aria-expanded={showSidebarMobile}
            onClick={() => setShowSidebarMobile((v) => !v)}
            className="rounded-xl border border-white/[0.08] bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-300 transition hover:bg-white/[0.08] lg:hidden"
          >
            {showSidebarMobile ? "Hide Info" : "Lead Info"}
          </button>

          <button
            type="button"
            disabled={endingCall || loadingSession}
            onClick={handleEndAndDebrief}
            className="inline-flex items-center gap-1.5 rounded-xl bg-rose-500/90 px-3.5 py-2 text-xs font-semibold text-white shadow-lg shadow-rose-950/40 transition hover:bg-rose-500 active:scale-[0.98] disabled:opacity-50"
          >
            <svg className="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M10.68 13.31a16 16 0 003.41 2.6l1.27-1.27a2 2 0 012.11-.45 12.84 12.84 0 002.81.7 2 2 0 011.72 2v3a2 2 0 01-2.18 2 19.79 19.79 0 01-8.63-3.07 19.42 19.42 0 01-3.33-2.67m-2.67-3.34a19.79 19.79 0 01-3.07-8.63A2 2 0 014.11 2h3a2 2 0 012 1.72 12.84 12.84 0 00.7 2.81 2 2 0 01-.45 2.11L8.09 9.91" />
              <line x1="22" y1="2" x2="2" y2="22" />
            </svg>
            {endingCall ? "Analyzing..." : callEnded ? "View Debrief" : "End Call"}
          </button>
        </div>
      </header>

      {/* Main Split Workspace */}
      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        {/* Center Call Stage */}
        <section className="flex min-w-0 flex-1 flex-col">
          {/* Prospect Live Presence Strip */}
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-white/[0.05] bg-[#0c0d14]/70 px-4 py-3 sm:px-5">
            <div className="flex min-w-0 items-center gap-3.5">
              <div className="relative flex h-11 w-11 shrink-0 items-center justify-center">
                {isAiSpeaking && (
                  <span className="animate-pulse-ring absolute inset-0 rounded-full border-2 border-violet-400/70" />
                )}
                <div
                  className={`flex h-11 w-11 items-center justify-center rounded-full border text-xs font-bold transition-all ${
                    isAiSpeaking
                      ? "border-violet-400/70 bg-gradient-to-br from-violet-600/40 to-indigo-600/40 text-white shadow-[0_0_24px_rgba(139,92,246,0.4)]"
                      : "border-white/[0.1] bg-white/[0.05] text-zinc-200"
                  }`}
                >
                  {getInitials(leadCard?.full_name)}
                </div>
              </div>

              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-white">{firstName}</span>
                  {isAiSpeaking ? (
                    <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-violet-300">
                      <span className="flex h-3 items-center gap-0.5">
                        {[0, 120, 240, 80, 180].map((delay, i) => (
                          <span
                            key={i}
                            style={{ animationDelay: `${delay}ms` }}
                            className="animate-wave-bar h-3 w-0.5 rounded-full bg-violet-400"
                          />
                        ))}
                      </span>
                      Speaking
                    </span>
                  ) : processingTurn ? (
                    <span className="text-[11px] font-medium text-amber-300">Thinking...</span>
                  ) : isRecording ? (
                    <span className="text-[11px] font-medium text-rose-300">Listening to you...</span>
                  ) : (
                    <span className="text-[11px] text-zinc-400">On the line</span>
                  )}
                </div>
                <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-zinc-400">
                  {pinnedVoice && <span className="truncate">{pinnedVoice.voice_label}</span>}
                  {!isPracticeBranch && (callNumber > 1 || daysElapsed != null) && (
                    <span className="rounded-md border border-sky-500/30 bg-sky-500/10 px-1.5 py-0.5 text-[10px] font-medium text-sky-300">
                      Follow-Up Call · Day +{daysElapsed ?? 3}
                    </span>
                  )}
                  {llmFallbackActive && (
                    <span
                      title="Live LLM rate-limited or unreachable; using local fallback replies"
                      className="rounded-md border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-300"
                    >
                      Fallback LLM
                    </span>
                  )}
                  <span className="rounded bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10px] text-zinc-400 sm:hidden">
                    {formatDuration(elapsedSec)}
                  </span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[10px] font-medium capitalize sm:hidden ${getMoodStyle(
                      liveMood
                    )}`}
                  >
                    {liveMood}
                  </span>
                </div>
              </div>
            </div>

            {isAiSpeaking && (
              <button
                type="button"
                onClick={stopVoicePlayback}
                className="rounded-xl border border-white/[0.1] bg-white/[0.05] px-3 py-1.5 text-[11px] font-medium text-zinc-300 transition hover:bg-white/[0.1] hover:text-white"
              >
                Mute / Stop Voice
              </button>
            )}
          </div>

          {/* Practice Branch Banner */}
          {isPracticeBranch && (
            <div className="mx-4 mt-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-sky-500/35 bg-sky-500/10 px-4 py-2.5 text-xs text-sky-100 sm:mx-5">
              <div>
                <strong className="text-sky-300">
                  Practice Branch · Retrying from Turn #{branchFromTurnIndex ?? 0}
                </strong>{" "}
                — Isolated sandbox; your original call history and customer memory remain untouched.
              </div>
              {parentSessionId && (
                <Link
                  href={`/debrief/${parentSessionId}`}
                  className="shrink-0 rounded-lg border border-sky-400/30 bg-sky-500/15 px-2.5 py-1 text-[11px] font-medium text-sky-200 transition hover:bg-sky-500/25"
                >
                  Original Debrief
                </Link>
              )}
            </div>
          )}

          {/* Alerts / Outcome Banner */}
          {errorBanner && (
            <div
              role="alert"
              aria-live="polite"
              className="mx-4 mt-3 flex items-center justify-between gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200 sm:mx-5"
            >
              <span>{errorBanner}</span>
              <button
                type="button"
                aria-label="Dismiss notification"
                onClick={() => setErrorBanner(null)}
                className="shrink-0 px-1 text-amber-300 hover:text-white"
              >
                ✕
              </button>
            </div>
          )}

          {callEnded && (
            <div className="mx-4 mt-3 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-violet-500/40 bg-violet-500/15 px-4 py-3 sm:mx-5">
              <div className="text-xs text-zinc-100">
                <strong className="capitalize text-violet-200">
                  Call Ended · {callOutcome.replace(/_/g, " ")}
                </strong>{" "}
                — Ready to reveal hidden budget, bluffs, and coaching feedback.
              </div>
              <button
                type="button"
                disabled={endingCall}
                onClick={handleEndAndDebrief}
                className="rounded-xl bg-violet-600 px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-violet-500 disabled:opacity-50"
              >
                {endingCall ? "Analyzing..." : "Open Debrief →"}
              </button>
            </div>
          )}

          {/* Transcript Feed */}
          <div className="flex-1 space-y-4 overflow-y-auto px-4 py-5 sm:px-5">
            {loadingSession ? (
              <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
                <span className="h-6 w-6 animate-spin rounded-full border-2 border-violet-500/30 border-t-violet-400" />
                <p className="text-xs text-zinc-400">Connecting to prospect...</p>
              </div>
            ) : (
              turns.map((t) => {
                const isRep = t.speaker === "trainee";
                return (
                  <div
                    key={`${t.turn_index}-${t.speaker}`}
                    className={`animate-message-in flex flex-col ${isRep ? "items-end" : "items-start"}`}
                  >
                    <div
                      className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed sm:max-w-[78%] ${
                        isRep
                          ? "rounded-br-md bg-gradient-to-br from-violet-600 to-indigo-600 text-white shadow-md shadow-violet-950/30"
                          : "rounded-bl-md border border-white/[0.08] bg-[#141621] text-zinc-100"
                      }`}
                    >
                      <p className="whitespace-pre-wrap break-words">{t.transcript}</p>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2 px-1 text-[11px] text-zinc-400">
                      <span>{isRep ? "You" : firstName}</span>
                      {t.detected_price_offer != null && (
                        <span className="rounded-md border border-amber-500/25 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] text-amber-300">
                          Offer ₹{t.detected_price_offer.toLocaleString("en-IN")}
                        </span>
                      )}
                      {!isRep && t.is_fallback && (
                        <span
                          title="Free-tier LLM rate-limited; generated via local fallback"
                          className="rounded-md border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-300"
                        >
                          Fallback reply
                        </span>
                      )}
                      {!isRep && (t.llm_latency_ms || t.tts_latency_ms) ? (
                        <span className="font-mono text-[10px] text-zinc-500">
                          {t.llm_latency_ms || 0}ms · TTS {t.tts_latency_ms || 0}ms
                        </span>
                      ) : null}
                    </div>
                  </div>
                );
              })
            )}

            {liveDraft && (
              <div className="animate-message-in flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-md border border-violet-500/35 bg-violet-500/10 px-4 py-2.5 text-sm italic text-violet-200 sm:max-w-[78%]">
                  <span className="whitespace-pre-wrap break-words">{liveDraft}</span>
                  <span className="ml-1 inline-block h-3.5 w-0.5 animate-pulse bg-violet-300 align-middle" />
                </div>
              </div>
            )}

            {processingTurn && (
              <div className="animate-message-in flex items-start" aria-label="Prospect is responding">
                <div className="flex items-center gap-1.5 rounded-2xl rounded-bl-md border border-white/[0.07] bg-[#141621] px-4 py-3">
                  <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-zinc-400 [animation-delay:0ms]" />
                  <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-zinc-400 [animation-delay:150ms]" />
                  <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-zinc-400 [animation-delay:300ms]" />
                </div>
              </div>
            )}

            <div ref={transcriptEndRef} />
          </div>

          {/* Ergonomic Voice & Input Dock */}
          <div className="shrink-0 border-t border-white/[0.07] bg-[#0c0d14]/95 px-4 py-3.5 backdrop-blur-xl sm:px-5 sm:py-4">
            <div className="mx-auto max-w-2xl space-y-2.5 sm:space-y-3">
              {/* Primary Voice Controls Row */}
              <div className="flex items-center justify-center gap-2 sm:gap-3">
                {/* Mode Toggle Pill (visible on mobile + desktop) */}
                <div
                  role="group"
                  aria-label="Microphone capture mode"
                  className="flex shrink-0 rounded-xl border border-white/[0.07] bg-[#090a0f] p-1 text-[11px]"
                >
                  <button
                    type="button"
                    aria-pressed={micMode === "ptt"}
                    onClick={(e) => {
                      if (isRecording) stopMicCapture();
                      setMicMode("ptt");
                      e.currentTarget.blur();
                    }}
                    className={`rounded-lg px-2.5 py-1.5 font-medium transition ${
                      micMode === "ptt" ? "bg-white/[0.1] text-white" : "text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    Hold
                  </button>
                  <button
                    type="button"
                    aria-pressed={micMode === "toggle"}
                    onClick={(e) => {
                      if (isRecording) stopMicCapture();
                      setMicMode("toggle");
                      e.currentTarget.blur();
                    }}
                    className={`rounded-lg px-2.5 py-1.5 font-medium transition ${
                      micMode === "toggle" ? "bg-white/[0.1] text-white" : "text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    Tap
                  </button>
                </div>

                {/* Main Tactile Mic Button */}
                {micMode === "ptt" ? (
                  <button
                    type="button"
                    disabled={processingTurn || callEnded || loadingSession}
                    onPointerDown={(e) => {
                      e.currentTarget.setPointerCapture(e.pointerId);
                      void startMicCapture();
                    }}
                    onPointerUp={(e) => {
                      if (e.currentTarget.hasPointerCapture(e.pointerId)) {
                        e.currentTarget.releasePointerCapture(e.pointerId);
                      }
                      stopMicCapture();
                    }}
                    onPointerCancel={() => stopMicCapture()}
                    className={`relative flex flex-1 max-w-sm touch-none items-center justify-center gap-2 rounded-2xl px-4 py-3 text-xs font-semibold transition-all select-none active:scale-[0.98] disabled:opacity-40 sm:gap-2.5 sm:px-6 sm:py-3.5 sm:text-sm ${
                      isRecording
                        ? "bg-rose-500 text-white shadow-[0_0_32px_rgba(244,63,94,0.45)] ring-4 ring-rose-500/25"
                        : "bg-emerald-500 text-zinc-950 shadow-[0_8px_24px_-6px_rgba(16,185,129,0.55)] hover:bg-emerald-400"
                    }`}
                  >
                    {isRecording ? (
                      <>
                        <span className="flex h-4 items-center gap-0.5">
                          {[0, 100, 200, 120].map((d, i) => (
                            <span
                              key={i}
                              style={{ animationDelay: `${d}ms` }}
                              className="animate-wave-bar h-4 w-0.5 rounded-full bg-white"
                            />
                          ))}
                        </span>
                        Listening — Release to Send
                      </>
                    ) : (
                      <>
                        <svg className="h-4.5 w-4.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <path d="M12 1a3 3 0 00-3 3v8a3 3 0 006 0V4a3 3 0 00-3-3z" />
                          <path d="M19 10v2a7 7 0 01-14 0v-2M12 19v4M8 23h8" />
                        </svg>
                        Hold to Speak
                        <kbd className="hidden rounded bg-black/20 px-1.5 py-0.5 font-mono text-[10px] font-medium sm:inline-block">
                          Space
                        </kbd>
                      </>
                    )}
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={processingTurn || callEnded || loadingSession}
                    onClick={() => (isRecording ? stopMicCapture() : void startMicCapture())}
                    className={`relative flex flex-1 max-w-sm items-center justify-center gap-2 rounded-2xl px-4 py-3 text-xs font-semibold transition-all active:scale-[0.98] disabled:opacity-40 sm:gap-2.5 sm:px-6 sm:py-3.5 sm:text-sm ${
                      isRecording
                        ? "bg-rose-500 text-white shadow-[0_0_32px_rgba(244,63,94,0.45)] ring-4 ring-rose-500/25"
                        : "bg-violet-600 text-white shadow-[0_8px_24px_-6px_rgba(124,58,237,0.55)] hover:bg-violet-500"
                    }`}
                  >
                    {isRecording ? (
                      <>
                        <span className="h-2.5 w-2.5 rounded-sm bg-white" />
                        Tap to Stop &amp; Send
                      </>
                    ) : (
                      <>
                        <svg className="h-4.5 w-4.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <path d="M12 1a3 3 0 00-3 3v8a3 3 0 006 0V4a3 3 0 00-3-3z" />
                          <path d="M19 10v2a7 7 0 01-14 0v-2M12 19v4M8 23h8" />
                        </svg>
                        Tap to Speak
                      </>
                    )}
                  </button>
                )}
              </div>

              {/* Sleek Text Input Bar */}
              <form onSubmit={handleTextSubmit} className="relative flex items-center gap-2">
                <input
                  value={textInput}
                  disabled={processingTurn || callEnded || loadingSession}
                  onChange={(e) => setTextInput(e.target.value)}
                  aria-label="Type your reply"
                  placeholder="Or type your reply in English / Hinglish and press Enter..."
                  className="w-full rounded-xl border border-white/[0.08] bg-[#131520] py-2.5 pl-4 pr-20 text-xs text-zinc-100 placeholder:text-zinc-500 transition focus:border-violet-500/60 focus:outline-none disabled:opacity-40"
                />
                <button
                  type="submit"
                  disabled={processingTurn || callEnded || loadingSession || !textInput.trim()}
                  className="absolute right-1.5 inline-flex items-center gap-1 rounded-lg bg-white/[0.1] px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-violet-600 disabled:opacity-30"
                >
                  Send
                </button>
              </form>
            </div>
          </div>
        </section>

        {/* Mobile Drawer Backdrop */}
        {showSidebarMobile && (
          <div
            role="presentation"
            aria-hidden="true"
            onClick={() => setShowSidebarMobile(false)}
            className="fixed inset-x-0 bottom-0 top-14 z-30 bg-black/65 backdrop-blur-[2px] lg:hidden"
          />
        )}

        {/* Right Info Rail */}
        <aside
          aria-label="Lead and audio details"
          className={`${
            showSidebarMobile
              ? "fixed bottom-0 right-0 top-14 z-40 flex w-[min(20rem,85vw)] shadow-2xl"
              : "hidden"
          } shrink-0 flex-col gap-3 overflow-y-auto border-l border-white/[0.06] bg-[#0d0e15] p-4 pb-6 lg:static lg:z-auto lg:flex lg:w-80`}
        >
          {/* Mobile Drawer Header */}
          <div className="flex items-center justify-between border-b border-white/[0.06] pb-2.5 lg:hidden">
            <span className="text-xs font-semibold text-white">Call Info &amp; Audio</span>
            <button
              type="button"
              aria-label="Close lead info drawer"
              onClick={() => setShowSidebarMobile(false)}
              className="flex h-7 w-7 items-center justify-center rounded-lg border border-white/[0.08] bg-white/[0.04] text-xs text-zinc-300 transition hover:bg-white/[0.1] hover:text-white"
            >
              ✕
            </button>
          </div>

          {/* CRM Lead Card */}
          <div className="rounded-2xl border border-white/[0.07] bg-[#12131c] p-3.5">
            <div className="mb-2.5 flex flex-wrap items-center justify-between gap-1.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                CRM Lead ({leadCard?.level || "basic"})
              </span>
              <div className="flex flex-wrap items-center gap-1">
                {selfMemoryActive && (
                  <span
                    title="Persona has a grounded personal backstory and remembers facts disclosed during the call"
                    className="rounded-full border border-violet-500/30 bg-violet-500/10 px-2 py-0.5 text-[10px] font-medium text-violet-300"
                  >
                    Self-Memory Active
                  </span>
                )}
                <span className="rounded-full border border-white/[0.07] bg-white/[0.03] px-2 py-0.5 text-[10px] text-zinc-400">
                  Budget Hidden
                </span>
              </div>
            </div>

            {leadCard ? (
              <dl className="space-y-2.5 text-xs">
                <div>
                  <dt className="text-[10px] uppercase tracking-wider text-zinc-500">Prospect</dt>
                  <dd className="mt-0.5 font-semibold text-white">{leadCard.full_name}</dd>
                </div>
                {leadCard.profession && (
                  <div>
                    <dt className="text-[10px] uppercase tracking-wider text-zinc-500">Profile</dt>
                    <dd className="mt-0.5 text-zinc-300">
                      {leadCard.age ? `${leadCard.age} yrs · ` : ""}
                      {leadCard.profession}
                      {leadCard.city ? ` (${leadCard.city})` : ""}
                    </dd>
                  </div>
                )}
                <div>
                  <dt className="text-[10px] uppercase tracking-wider text-zinc-500">Lead Source</dt>
                  <dd className="mt-0.5 text-zinc-300">{leadCard.lead_source}</dd>
                </div>
                {leadCard.known_requirement && (
                  <div>
                    <dt className="text-[10px] uppercase tracking-wider text-zinc-500">Known Inquiry</dt>
                    <dd className="mt-0.5 leading-relaxed text-zinc-300">{leadCard.known_requirement}</dd>
                  </div>
                )}
              </dl>
            ) : (
              <p className="text-xs text-zinc-500">Loading lead card...</p>
            )}
          </div>

          {/* Follow-Up Prior Call Memory Card */}
          {(callNumber > 1 || relationshipMemory.length > 0) && (
            <div className="rounded-2xl border border-sky-500/25 bg-sky-500/[0.06] p-3.5 text-xs">
              <div className="mb-2 flex items-center justify-between gap-2">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-sky-300">
                  Follow-Up Call · Day +{daysElapsed ?? 3}
                </span>
                <span className="rounded-full border border-sky-500/25 bg-sky-500/10 px-2 py-0.5 font-mono text-[10px] text-sky-200">
                  Call #{callNumber}
                </span>
              </div>
              {relationshipMemory.length > 0 ? (
                <div className="space-y-2">
                  {relationshipMemory.slice(-2).map((mem, idx) => (
                    <div
                      key={`${mem.call_number}-${idx}`}
                      className="rounded-xl border border-white/[0.06] bg-[#0a0b10]/80 p-2.5 text-[11px]"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-1 text-[10px] text-zinc-400">
                        <span className="font-semibold text-zinc-200">
                          Call #{mem.call_number} · {mem.outcome.replace(/_/g, " ")}
                        </span>
                        {mem.lowest_price_offered != null && (
                          <span className="font-mono text-amber-300">
                            ₹{mem.lowest_price_offered.toLocaleString("en-IN")}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 break-words leading-relaxed text-zinc-300">{mem.summary_text}</p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-[11px] text-zinc-300">
                  Prospect remembers your prior conversation, voice, and claims.
                </p>
              )}
            </div>
          )}

          {/* Product Card */}
          {productInfo && (
            <div className="rounded-2xl border border-white/[0.07] bg-[#12131c] p-3.5 text-xs">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Pitching</div>
              <div className="mt-1 break-words font-semibold text-white">{productInfo.name}</div>
              <div className="mt-1.5 inline-block rounded-lg border border-emerald-500/20 bg-emerald-500/10 px-2.5 py-1 font-mono text-xs font-semibold text-emerald-300">
                ₹{productInfo.selling_price.toLocaleString("en-IN")}
              </div>
              <p className="mt-2 break-words leading-relaxed text-zinc-400">{productInfo.short_description}</p>
            </div>
          )}

          {/* Audio Controls */}
          <div className="space-y-3 rounded-2xl border border-white/[0.07] bg-[#12131c] p-3.5 text-xs">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">Audio Settings</div>

            <div>
              <label htmlFor="stt-source" className="mb-1.5 block text-[11px] text-zinc-400">
                Speech Recognition
              </label>
              <select
                id="stt-source"
                value={sttCaptureMode}
                onChange={(e) => setSttCaptureMode(e.target.value as "browser_free" | "server_audio")}
                className="w-full rounded-xl border border-white/[0.09] bg-[#090a0f] px-3 py-2 text-xs text-zinc-200 focus:border-violet-500 focus:outline-none"
              >
                <option value="browser_free">Browser Live STT (Instant, Free)</option>
                <option value="server_audio">Server Sarvam / Whisper STT</option>
              </select>
            </div>

            <label
              className={`flex items-center justify-between gap-2 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3 py-2.5 ${
                isPinnedBrowserVoice ? "opacity-80" : "cursor-pointer"
              }`}
            >
              <div>
                <span className="block text-[11px] text-zinc-300">0-Credit Browser Voice</span>
                {isPinnedBrowserVoice && (
                  <span className="block text-[10px] text-emerald-400">Session pinned to 0-credit mode</span>
                )}
              </div>
              <input
                type="checkbox"
                checked={silentDevVoice || isPinnedBrowserVoice}
                disabled={isPinnedBrowserVoice}
                onChange={(e) => setSilentDevVoice(e.target.checked)}
                className="h-4 w-4 accent-violet-500"
              />
            </label>
          </div>
        </aside>
      </div>
    </div>
  );
}
