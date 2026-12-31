"use client";

import { mayResumeMic } from "@/lib/voice-failover";
import { use, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { LiveVoice } from "@/lib/realtime";
import { Duplex } from "@/lib/duplex";
import { connectInput, prepareInput } from "@/lib/voice-input";
import { deliveryWav, keepTurn } from "@/lib/delivery";
import { downsampleTo16k, encodeWav16BitMono } from "@/lib/audio-recorder";
import { endPauseMs, shouldCutIn } from "@/lib/turn-taking";
import { ProviderModeBadge } from "@/components/ProviderModeBadge";
import {
  GeminiLiveWebRTCClient,
  type WebRTCConnectionStatus,
} from "@/lib/gemini-live-webrtc";
import { useRouter } from "next/navigation";
import {
  API_BASE,
  ActualProviders,
  CoworkActionItem,
  DocVerificationDetail,
  LeadCard,
  PinnedVoice,
  ProviderModeInfo,
  ProviderModeKey,
  RelationshipMemoryEntry,
  SessionDocumentItem,
  SessionTurnRecord,
  VaultDocItem,
  apiFetch,
  endSession,
  executeCoworkAction,
  extractApiError,
  fetchCoworkActions,
  fetchCoworkVaultDocs,
  fetchSessionDocuments,
  fetchSessionState,
  sendCoworkVoiceCommand,
  speculateTurn,
  uploadSessionDocument,
} from "@/lib/api";
import { CoworkActionList } from "@/components/StudioVoiceAndCoworkPanel";
import { DealCalculatorDrawer } from "@/components/DealCalculatorDrawer";
import { VoiceAuraOrb } from "@/components/VoiceAuraOrb";
import { Hero3DOrb } from "@/components/Hero3DOrb";
import {
  AudioPlayerQueue,
  BrowserSpeechHandle,
  MicLevelMonitorHandle,
  pickSupportedAudioMimeType,
  startBrowserSpeechCapture,
  startMicLevelMonitor,
} from "@/lib/audio-recorder";
import {
  RingbackHandle,
  TelephonyAmbience,
  playHangupTone,
  playIndianRingback,
} from "@/lib/telephony-audio";

const COWORK_WAKE_RE = /^\s*(?:hey|hi|ok(?:ay)?|yo|hello|excuse me)?[,\s]*co[\s-]?work(?:er)?\b/i;

type TurnItem = SessionTurnRecord & {
  optimistic_id?: string;
  streaming_id?: string;
};

interface BootPayload {
  session_id: string;
  lead_card: LeadCard;
  pinned_voice: PinnedVoice;
  provider_mode?: ProviderModeKey;
  provider_mode_info?: ProviderModeInfo;
  coach_whisper?: string;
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
  call_type?: "cold_call" | "warm_inbound";
  is_practice_branch?: boolean;
  challenge_tip?: string | null;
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
  if (m.includes("hanging") || m.includes("frustrated")) {
    return "border-rose-500/45 bg-rose-500/15 text-rose-200";
  }
  if (m.includes("irritated") || m.includes("impatient")) {
    return "border-orange-500/40 bg-orange-500/15 text-orange-200";
  }
  if (m.includes("annoyed") || m.includes("suspicious") || m.includes("defensive")) {
    return "border-amber-500/35 bg-amber-500/12 text-amber-200";
  }
  if (m.includes("skeptical")) {
    return "border-yellow-500/25 bg-yellow-500/10 text-yellow-200";
  }
  if (m.includes("convinced") || m.includes("engaged")) {
    return "border-emerald-500/40 bg-emerald-500/15 text-emerald-200";
  }
  if (m.includes("impressed") || m.includes("leaning") || m.includes("appreciative")) {
    return "border-teal-500/35 bg-teal-500/12 text-teal-200";
  }
  if (m.includes("interested") || m.includes("curious") || m.includes("warming")) {
    return "border-sky-500/30 bg-sky-500/10 text-sky-200";
  }
  return "border-sky-200/[0.22] bg-white/[0.04] text-zinc-300";
}

function getCustomerInterruptThresholdSec(mood: string): number {
  const m = mood.toLowerCase();
  if (m.includes("frustrated") || m.includes("irritated") || m.includes("impatient")) return 6.5;
  if (m.includes("annoyed") || m.includes("suspicious") || m.includes("skeptical")) return 9.5;
  if (m.includes("interested") || m.includes("impressed") || m.includes("convinced")) return 18.0;
  return 13.0;
}

function coworkFeedback(action?: CoworkActionItem) {
  if (action?.status === "cancelled") return "Draft cancelled";
  if (action?.status === "private") return "Private answer in Cowork";
  if (action?.status === "already_shared") return "Already shared on this call";
  if (action?.buyer_notified) return "Shared in simulation · " + action.shared_files?.join(", ");
  return action?.channel === "calendar" ? "Calendar draft ready · " + action.body : "Draft ready · Nothing sent";
}

export default function LiveCallPage({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = use(params);
  const router = useRouter();

  const voiceLink = useRef<LiveVoice | null>(null);
  const suppressOutput = useRef(false);
  const [duplexStatus, setDuplexStatus] = useState("Starting");
  const playerRef = useRef<AudioPlayerQueue>(new AudioPlayerQueue());
  const playVoiceGenRef = useRef<number>(0);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const micMonitorRef = useRef<MicLevelMonitorHandle | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const browserSpeechRef = useRef<BrowserSpeechHandle | null>(null);
  const interruptedThisTurnRef = useRef<boolean>(false);
  const customerInterruptedThisTurnRef = useRef<boolean>(false);
  const customerInterruptFiredRef = useRef<boolean>(false);
  const recordingStartTsRef = useRef<number>(0);
  const lastSpeechAt = useRef(0);
  const currentWords = useRef("");
  const turnsSinceCustomerInterruptRef = useRef<number>(2);
  const isRecordingRef = useRef<boolean>(false);
  const pttReleasedEarlyRef = useRef<boolean>(false);
  const processingTurnRef = useRef<boolean>(false);
  const streamAbortRef = useRef<AbortController | null>(null);
  const samples = useRef<Blob[]>([]);
  const reviewEnabled = useRef(false);
  const [reviewActive, setReviewActive] = useState(false);
  const endingCallRef = useRef<boolean>(false);
  const utteranceIdRef = useRef<string | null>(null);
  const autoListenActiveRef = useRef<boolean>(false);
  const bootCacheRef = useRef<{ sessionId: string; payload: BootPayload } | null>(null);
  const ringbackHandleRef = useRef<RingbackHandle | null>(null);
  const ambienceRef = useRef<TelephonyAmbience | null>(null);
  const deadAirFiredTurnRef = useRef<number | null>(null);
  const prevCallEndedRef = useRef<boolean>(false);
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
  const finishVoiceReply = useRef(false);
  const [callOutcome, setCallOutcome] = useState<string>("in_progress");
  const [callType, setCallType] = useState<"cold_call" | "warm_inbound">("cold_call");
  const [isRinging, setIsRinging] = useState<boolean>(false);
  const [viewMode, setViewMode] = useState<"full" | "phone">("full");
  const [lineAudioEnabled, setLineAudioEnabled] = useState<boolean>(false);
  const [deadAirPromptVisible, setDeadAirPromptVisible] = useState<boolean>(false);
  const [elapsedSec, setElapsedSec] = useState<number>(0);

  // Phase 2 metadata: Follow-up memory, Practice branch, Persona self-memory
  const [challengeTip, setChallengeTip] = useState<string | null>(null);
  const [isPracticeBranch, setIsPracticeBranch] = useState<boolean>(false);
  const [parentSessionId, setParentSessionId] = useState<string | null>(null);
  const [branchFromTurnIndex, setBranchFromTurnIndex] = useState<number | null>(null);
  const [callNumber, setCallNumber] = useState<number>(1);
  const [daysElapsed, setDaysElapsed] = useState<number | null>(null);
  const [relationshipMemory, setRelationshipMemory] = useState<RelationshipMemoryEntry[]>([]);
  const [selfMemoryActive, setSelfMemoryActive] = useState<boolean>(false);

  const [micMode, setMicMode] = useState<"ptt" | "toggle" | "auto">("toggle");
  const [ttsMode, setTtsMode] = useState<"quality" | "fast">("fast");
  const [autoListenActive, setAutoListenActive] = useState<boolean>(false);
  const [speculatingDraft, setSpeculatingDraft] = useState<boolean>(false);
  const [micLevel, setMicLevel] = useState<number>(0);
  const [interruptedBanner, setInterruptedBanner] = useState<boolean>(false);
  const [customerCutInBanner, setCustomerCutInBanner] = useState<boolean>(false);
  const [allowCustomerInterrupts, setAllowCustomerInterrupts] = useState<boolean>(true);
  const [transcribingAudio, setTranscribingAudio] = useState<boolean>(false);
  const [coachWhisperEnabled, setCoachWhisperEnabled] = useState<boolean>(true);
  const [coachWhisper, setCoachWhisper] = useState<string>(
    "Start with discovery: ask about their current situation and top worry before quoting price."
  );
  const [sttCaptureMode, setSttCaptureMode] = useState<"browser_free" | "server_audio">("server_audio");
  const [silentDevVoice, setSilentDevVoice] = useState<boolean>(false);

  const [isRecording, setIsRecording] = useState<boolean>(false);
  const [isAiSpeaking, setIsAiSpeaking] = useState<boolean>(false);
  const [liveDraft, setLiveDraft] = useState<string>("");
  const [textInput, setTextInput] = useState<string>("");
  const [processingTurn, setProcessingTurn] = useState<boolean>(false);
  const [streamingReplyActive, setStreamingReplyActive] = useState<boolean>(false);
  const [endingCall, setEndingCall] = useState<boolean>(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [llmFallbackActive, setLlmFallbackActive] = useState<boolean>(false);
  const [providerModeInfo, setProviderModeInfo] = useState<ProviderModeInfo | null>(null);
  const [actualProviders, setActualProviders] = useState<ActualProviders | null>(null);
  const [nativeRequested, setNativeRequested] = useState(false);
  const [switchingVoice, setSwitchingVoice] = useState(false);
  const switchPending = useRef(false);
  const [backupEnabled, setBackupEnabled] = useState(true);
  const [backupNotice, setBackupNotice] = useState("");
  const callLifetime = useRef<AbortController | null>(null);
  useEffect(() => {
    const lifetime = new AbortController();
    callLifetime.current = lifetime;
    return () => lifetime.abort();
  }, [sessionId]);
  const [webrtcStatus, setWebrtcStatus] = useState<WebRTCConnectionStatus | null>(null);
  const [webrtcMuted, setWebrtcMuted] = useState<boolean>(false);
  const [webrtcFallbackToCascaded, setWebrtcFallbackToCascaded] = useState<boolean>(false);
  const [webrtcErrorNote, setWebrtcErrorNote] = useState<string | null>(null);
  const [webrtcCustomerInterim, setWebrtcCustomerInterim] = useState<string>("");
  const webrtcClientRef = useRef<GeminiLiveWebRTCClient | null>(null);
  const webrtcMutedRef = useRef<boolean>(false);
  const coworkPrevWebrtcMutedRef = useRef<boolean | null>(null);
  const isWebRTCActive = Boolean(
    providerModeInfo?.transport === "webrtc" && !webrtcFallbackToCascaded
  );
  const [showSidebarMobile, setShowSidebarMobile] = useState<boolean>(false);
  const [showCalcDrawer, setShowCalcDrawer] = useState<boolean>(false);
  const [sharedDocs, setSharedDocs] = useState<SessionDocumentItem[]>([]);
  const [uploadingDoc, setUploadingDoc] = useState<boolean>(false);
  const [docUploadNote, setDocUploadNote] = useState<string | null>(null);
  const [lastDocStatus, setLastDocStatus] = useState<"confirmed" | "mismatch" | "referenced" | null>(null);
  const [lastDocDetail, setLastDocDetail] = useState<DocVerificationDetail | null>(null);
  const [coworkActions, setCoworkActions] = useState<CoworkActionItem[]>([]);
  const [coworkInstruction, setCoworkInstruction] = useState<string>("");
  const [coworkRecipientEmail, setCoworkRecipientEmail] = useState<string>("");
  const [coworkSending, setCoworkSending] = useState<boolean>(false);
  const [coworkError, setCoworkError] = useState<string | null>(null);
  const [copiedCoworkActionId, setCopiedCoworkActionId] = useState<string | null>(null);
  const [vaultDocs, setVaultDocs] = useState<VaultDocItem[]>([]);
  const [coworkListening, setCoworkListening] = useState<boolean>(false);
  const [coworkToast, setCoworkToast] = useState<string | null>(null);
  const coworkRecorderRef = useRef<MediaRecorder | null>(null);
  const coworkStreamRef = useRef<MediaStream | null>(null);
  const coworkChunksRef = useRef<Blob[]>([]);
  const coworkSpeechRef = useRef<BrowserSpeechHandle | null>(null);
  const coworkListeningRef = useRef<boolean>(false);

  const submitCoworkVoiceResult = useCallback(
    async (payload: { transcript?: string; audioBlob?: Blob; filename?: string }) => {
      setCoworkSending(true);
      setCoworkError(null);
      setCoworkToast(null);
      try {
        const res = await sendCoworkVoiceCommand(sessionId, {
          ...payload,
          channel: "auto",
          recipient_email: coworkRecipientEmail.trim() || null,
        });
        if (Array.isArray(res.shared_rag_docs) && res.shared_rag_docs.length > 0) {
          setSharedDocs((prev) => {
            const seen = new Set(prev.map((d) => d.filename));
            return [...res.shared_rag_docs.filter((d) => !seen.has(d.filename)), ...prev];
          });
        }
        if (res.action?.id) {
          setCoworkActions((prev) => [res.action, ...prev.filter((a) => a.id !== res.action.id)]);
        }
        setCoworkToast(coworkFeedback(res.action));
        setTimeout(() => setCoworkToast(null), 5000);
      } catch (err) {
        setCoworkError(err instanceof Error ? err.message : "Cowork voice command failed.");
      } finally {
        setCoworkSending(false);
      }
    },
    [sessionId, coworkRecipientEmail]
  );

  const restoreWebrtcAfterCowork = useCallback(() => {
    if (coworkPrevWebrtcMutedRef.current !== null && webrtcClientRef.current) {
      const prevMuted = coworkPrevWebrtcMutedRef.current;
      coworkPrevWebrtcMutedRef.current = null;
      if (!prevMuted && !webrtcMutedRef.current) {
        webrtcClientRef.current.setMuted(false);
      }
    }
  }, []);

  const stopCoworkListening = useCallback(() => {
    coworkListeningRef.current = false;
    setCoworkListening(false);
    restoreWebrtcAfterCowork();
    if (coworkSpeechRef.current) {
      try {
        coworkSpeechRef.current.stop();
      } catch {
        // ignore
      }
      coworkSpeechRef.current = null;
    }
    if (coworkRecorderRef.current && coworkRecorderRef.current.state !== "inactive") {
      try {
        coworkRecorderRef.current.stop();
      } catch {
        // ignore
      }
    }
    if (coworkStreamRef.current) {
      coworkStreamRef.current.getTracks().forEach((t) => t.stop());
      coworkStreamRef.current = null;
    }
  }, []);

  const toggleHeyCowork = useCallback(async () => {
    if (coworkSending || callEnded) return;
    if (coworkListeningRef.current) {
      stopCoworkListening();
      return;
    }
    autoListenActiveRef.current = false;
    setAutoListenActive(false);
    // Stop playing audio locally without triggering a customer interruption penalty
    playVoiceGenRef.current += 1;
    playerRef.current.stop();
    setIsAiSpeaking(false);
    setCoworkError(null);
    setCoworkToast(null);
    if (isWebRTCActive && webrtcClientRef.current) {
      coworkPrevWebrtcMutedRef.current = webrtcClientRef.current.isMuted();
      if (!coworkPrevWebrtcMutedRef.current) {
        webrtcClientRef.current.setMuted(true);
      }
    }
    coworkListeningRef.current = true;
    setCoworkListening(true);

    if (sttCaptureMode === "browser_free") {
      let latest = "";
      coworkSpeechRef.current = startBrowserSpeechCapture(
        pinnedVoice?.language_code || "en-IN",
        (txt) => {
          latest = txt;
        },
        (finalTxt) => {
          const spoken = (finalTxt || latest).trim();
          coworkListeningRef.current = false;
          setCoworkListening(false);
          coworkSpeechRef.current = null;
          restoreWebrtcAfterCowork();
          if (spoken) {
            void submitCoworkVoiceResult({ transcript: spoken });
          } else {
            setCoworkError("Didn't catch a Cowork command. Try: 'Hey Cowork, share the pricing doc'.");
          }
        },
        (msg) => {
          coworkListeningRef.current = false;
          setCoworkListening(false);
          coworkSpeechRef.current = null;
          restoreWebrtcAfterCowork();
          setCoworkError(msg);
        }
      );
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!coworkListeningRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        restoreWebrtcAfterCowork();
        return;
      }
      coworkStreamRef.current = stream;
      coworkChunksRef.current = [];
      const mimeType = pickSupportedAudioMimeType();
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      coworkRecorderRef.current = recorder;
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) coworkChunksRef.current.push(ev.data);
      };
      recorder.onstop = () => {
        const blob = new Blob(coworkChunksRef.current, { type: recorder.mimeType || "audio/webm" });
        coworkChunksRef.current = [];
        coworkRecorderRef.current = null;
        if (coworkStreamRef.current) {
          coworkStreamRef.current.getTracks().forEach((t) => t.stop());
          coworkStreamRef.current = null;
        }
        coworkListeningRef.current = false;
        setCoworkListening(false);
        restoreWebrtcAfterCowork();
        if (blob.size > 500) {
          void submitCoworkVoiceResult({ audioBlob: blob });
        } else {
          setCoworkError("Recording was too short. Click Hey Cowork and say which doc to share.");
        }
      };
      recorder.start();
    } catch (err) {
      coworkListeningRef.current = false;
      setCoworkListening(false);
      restoreWebrtcAfterCowork();
      setCoworkError(err instanceof Error ? err.message : "Microphone access denied for Cowork.");
    }
  }, [
    coworkSending,
    callEnded,
    isWebRTCActive,
    restoreWebrtcAfterCowork,
    stopCoworkListening,
    sttCaptureMode,
    pinnedVoice?.language_code,
    submitCoworkVoiceResult,
  ]);

  const handleRunCoworkAction = async (
    instructionOverride?: string,
    channelOverride?: "auto" | "email" | "whatsapp" | "calendar"
  ) => {
    const instr = (instructionOverride ?? coworkInstruction).trim();
    if (!instr || coworkSending) return;
    setCoworkSending(true);
    setCoworkError(null);
    try {
      const res = await executeCoworkAction(sessionId, {
        instruction: instr,
        channel: channelOverride ?? "auto",
        recipient_email: coworkRecipientEmail.trim() || null,
      });
      if (Array.isArray(res.actions) && res.actions.length > 0) {
        setCoworkActions(res.actions);
      } else if (res.action?.id) {
        setCoworkActions((prev) => [res.action, ...prev.filter((a) => a.id !== res.action.id)]);
      }
      if (res.action?.shared_rag_docs?.length) {
        const added = res.action.shared_rag_docs;
        setSharedDocs(prev => [...added.filter(d => !prev.some(old => old.filename === d.filename)), ...prev]);
      }
      if (!instructionOverride) setCoworkInstruction("");
    } catch (err) {
      setCoworkError(err instanceof Error ? err.message : "Could not run Cowork action.");
    } finally {
      setCoworkSending(false);
    }
  };

  const handleShareDocument = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || callEnded) return;
    setUploadingDoc(true);
    setDocUploadNote(null);
    setErrorBanner(null);
    try {
      const doc = await uploadSessionDocument(sessionId, file);
      setSharedDocs((prev) => [doc, ...prev]);
      setDocUploadNote(
        doc.provider === "sarvam_doc_ai"
          ? `Shared "${doc.filename}" via Sarvam Doc AI (${doc.chunk_count} chunks)`
          : `Shared "${doc.filename}" (${doc.chunk_count} chunks ready)`
      );
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Could not share document.");
    } finally {
      setUploadingDoc(false);
      e.target.value = "";
    }
  };

  // Keep isAiSpeaking synced with AudioPlayerQueue (both single-turn & FIFO streaming chunks)
  useEffect(() => {
    const player = playerRef.current;
    player.setOnSpeakingChange((speaking) => setIsAiSpeaking(speaking));
    return () => {
      player.setOnSpeakingChange(null);
    };
  }, []);

  const stopVoicePlayback = useCallback(() => {
    voiceLink.current?.mute();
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
      if (endingCallRef.current) return;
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

  const toggleLineAudio = useCallback(() => {
    if (typeof window === "undefined") return;
    if (!ambienceRef.current) {
      ambienceRef.current = new TelephonyAmbience();
    }
    if (ambienceRef.current.isRunning()) {
      ambienceRef.current.stop();
      setLineAudioEnabled(false);
    } else {
      ambienceRef.current.start();
      setLineAudioEnabled(ambienceRef.current.isRunning());
    }
  }, []);

  // Live call duration timer
  useEffect(() => {
    if (callEnded || loadingSession || isRinging || (isWebRTCActive && webrtcStatus !== "live" && webrtcStatus !== "muted")) return;
    const id = window.setInterval(() => setElapsedSec((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [callEnded, loadingSession, isRinging, isWebRTCActive, webrtcStatus]);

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
    samples.current = [];
    reviewEnabled.current = Boolean((boot as {reviewVoice?: boolean} | null)?.reviewVoice);
    setReviewActive(reviewEnabled.current);
    if (boot) {
      setLeadCard(boot.lead_card);
      setPinnedVoice(boot.pinned_voice);
      setProductInfo(boot.product);
      if (boot.provider_mode_info) {
        setProviderModeInfo(boot.provider_mode_info);
      }
      if (boot.coach_whisper) {
        setCoachWhisper(boot.coach_whisper);
      }
      setIsPracticeBranch(Boolean(boot.is_practice_branch));
      setChallengeTip(boot.challenge_tip ?? null);
      setParentSessionId(boot.parent_session_id ?? null);
      setBranchFromTurnIndex(boot.branch_from_turn_index ?? null);
      setCallNumber(boot.call_number ?? 1);
      setDaysElapsed(boot.days_elapsed ?? null);
      setRelationshipMemory(boot.relationship_memory ?? []);
      setSelfMemoryActive(Boolean(boot.self_memory_active));
      if (boot.call_type) {
        setCallType(boot.call_type);
      }
      if (boot.live_mood_indicator) {
        setLiveMood(boot.live_mood_indicator);
      }

      fetchSessionDocuments(sessionId)
        .then((docs) => {
          if (!cancelled) setSharedDocs(docs);
        })
        .catch(() => {});
      fetchCoworkActions(sessionId)
        .then((res) => {
          if (!cancelled) setCoworkActions(res.actions || []);
        })
        .catch(() => {});
      fetchCoworkVaultDocs()
        .then((res) => {
          if (!cancelled) setVaultDocs(res.docs || []);
        })
        .catch(() => {});

      const finishBootLoading = () => {
        if (boot.provider_mode_info) {
          setLoadingSession(false);
        } else {
          fetchSessionState(sessionId)
            .then((data) => {
              if (!cancelled && data.provider_mode_info) {
                setProviderModeInfo(data.provider_mode_info);
              }
            })
            .catch(() => {})
            .finally(() => {
              if (!cancelled) setLoadingSession(false);
            });
        }
      };

      if (boot.opening_turn) {
        setTurns([boot.opening_turn]);
        if (
          boot.pinned_voice?.provider === "browser_fallback" ||
          boot.opening_turn.use_browser_speech_fallback
        ) {
          setSilentDevVoice(true);
        }
        finishBootLoading();
        const opening = boot.opening_turn;
        const shouldRing = !boot.is_practice_branch && boot.call_type === "cold_call";
        if (shouldRing) {
          setIsRinging(true);
          const handle = playIndianRingback(1);
          ringbackHandleRef.current = handle;
          void handle.promise.then(() => {
            if (ringbackHandleRef.current === handle) {
              ringbackHandleRef.current = null;
            }
            if (cancelled) return;
            setIsRinging(false);
            void playVoice({
              text: opening.transcript,
              audioBase64: opening.audio_base64,
              mimeType: opening.audio_mime_type,
              useBrowserFallback: opening.use_browser_speech_fallback,
              languageCode: boot.pinned_voice?.language_code,
            });
          });
        } else {
          setIsRinging(false);
          void playVoice({
            text: opening.transcript,
            audioBase64: opening.audio_base64,
            mimeType: opening.audio_mime_type,
            useBrowserFallback: opening.use_browser_speech_fallback,
            languageCode: boot.pinned_voice?.language_code,
          });
        }
      } else {
        setTurns(boot.turns || []);
        if (boot.pinned_voice?.provider === "browser_fallback") {
          setSilentDevVoice(true);
        }
        setIsRinging(false);
        finishBootLoading();
      }
      return () => {
        cancelled = true;
        ringbackHandleRef.current?.cancel();
        ringbackHandleRef.current = null;
        setIsRinging(false);
        stopVoicePlayback();
      };
    }

    setLoadingSession(true);
    fetchSessionDocuments(sessionId)
      .then((docs) => {
        if (!cancelled) setSharedDocs(docs);
      })
      .catch(() => {});

    fetchCoworkActions(sessionId)
      .then((res) => {
        if (!cancelled) setCoworkActions(res.actions || []);
      })
      .catch(() => {});

    fetchCoworkVaultDocs()
      .then((res) => {
        if (!cancelled) setVaultDocs(res.docs || []);
      })
      .catch(() => {});

    fetchSessionState(sessionId)
      .then((data) => {
        if (cancelled) return;
        setLeadCard(data.lead_card);
        setPinnedVoice(data.pinned_voice);
        if (data.provider_mode_info) {
          setProviderModeInfo(data.provider_mode_info);
        }
        setProductInfo(data.product);
        setTurns(data.turns || []);
        if (data.call_type) {
          setCallType(data.call_type);
        }
        const latestRagTurn = [...(data.turns || [])]
          .reverse()
          .find((t) => t.speaker === "trainee" && (t.doc_verification_status || t.doc_verification_detail));
        if (latestRagTurn) {
          setLastDocStatus(latestRagTurn.doc_verification_status ?? latestRagTurn.doc_verification_detail?.status ?? null);
          setLastDocDetail(latestRagTurn.doc_verification_detail ?? null);
        }
        setLiveMood(data.live_mood_indicator || "guarded");
        setIsPracticeBranch(Boolean(data.is_practice_branch));
        setChallengeTip(data.challenge_tip ?? null);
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
          prevCallEndedRef.current = true;
          setCallEnded(true);
          setCallOutcome(data.final_outcome);
        }
      })
      .catch((e) => {
        if (!cancelled) {
          if ((e as { status?: number })?.status === 401) {
            router.replace("/login");
            return;
          }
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
    try {
      const saved = localStorage.getItem("pitchcraft_tts_mode");
      if (saved === "fast" || saved === "quality") {
        setTtsMode(saved);
      }
    } catch {
      // ignore storage errors
    }
  }, []);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns, liveDraft, webrtcCustomerInterim, processingTurn]);

  const submitTurnToBackend = useCallback(
    async (opts: {
      transcript?: string;
      audioBlob?: Blob;
      interrupted?: boolean;
      customerInterruptedTrainee?: boolean;
      utteranceId?: string | null;
      capture?: number;
      reviewBlob?: Blob;
    }): Promise<boolean> => {
      if (endingCallRef.current || processingTurnRef.current || callEnded) return false;

      // Hands-free "Hey Cowork, ..." interception for Browser STT & typed text (zero buyer turn burned!)
      if (opts.transcript && COWORK_WAKE_RE.test(opts.transcript)) {
        setLiveDraft("");
        await submitCoworkVoiceResult({ transcript: opts.transcript });
        return true;
      }

      suppressOutput.current = false;
      const link = voiceLink.current;
      const voiceTurn = crypto.randomUUID();
      if (link) {
        link.turn = voiceTurn;
        playerRef.current.stop();
      }
      processingTurnRef.current = true;
      setProcessingTurn(true);
      setStreamingReplyActive(false);
      setSpeculatingDraft(false);
      setErrorBanner(null);

      // Render trainee bubble immediately (0ms perceived latency) before network round-trip
      const saveSample = () => {
        const blob = opts.reviewBlob ?? opts.audioBlob;
        if (!reviewEnabled.current || !blob || blob.size > 4000000) return;
        samples.current = keepTurn(samples.current, blob);
      };
      const optimisticId = `opt-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      const streamingId = `stream-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      const optimisticText = opts.transcript?.trim() || (opts.audioBlob ? "Sending voice message..." : "");
      if (optimisticText) {
        setLiveDraft("");
        setTurns((prev) => [
          ...prev,
          {
            turn_index: -Date.now(),
            speaker: "trainee",
            transcript: optimisticText,
            optimistic_id: optimisticId,
          },
        ]);
      }

      const buildForm = (capture = opts.capture) => {
        const form = new FormData();
        if (link?.channel) {
          form.append("voice_channel", link.channel);
          form.append("voice_turn", voiceTurn);
          form.append("inline_voice", "true");
          form.append("fast_start", "true");
        }
        if (opts.transcript) form.append("transcript", opts.transcript);
        if (capture) form.append("voice_capture", String(capture));
        else if (opts.audioBlob) {
          const mime = (opts.audioBlob.type || "").toLowerCase();
          const ext = mime.includes("mp4")
            ? "mp4"
            : mime.includes("ogg")
            ? "ogg"
            : mime.includes("wav")
            ? "wav"
            : "webm";
          form.append("audio_file", opts.audioBlob, `utterance.${ext}`);
        }
        if (opts.utteranceId) form.append("utterance_id", opts.utteranceId);
        const isCustCutIn = Boolean(opts.customerInterruptedTrainee);
        form.append("interrupted_customer", !isCustCutIn && opts.interrupted ? "true" : "false");
        form.append("customer_interrupted_trainee", isCustCutIn ? "true" : "false");
        const forceSilent = silentDevVoice || pinnedVoice?.provider === "browser_fallback";
        form.append("silent_dev", forceSilent ? "true" : "false");
        form.append("tts_mode", ttsMode);
        return form;
      };

      const submitNonStreamingFallback = async (): Promise<boolean> => {
        const res = await apiFetch(`${API_BASE}/api/sessions/${sessionId}/turn`, {
          method: "POST",
          body: buildForm(),
        });
        if (res.status === 401) {
          router.replace("/login");
          return false;
        }
        if (!res.ok) {
          throw new Error(await extractApiError(res, "Turn failed"));
        }
        const data = await res.json();
        if (data.cowork_intercepted) {
          setTurns((prev) => prev.filter((item) => item.optimistic_id !== optimisticId));
          const cw = (data.cowork || {}) as Record<string, unknown>;
          if (typeof cw.error === "string" && cw.error) {
            setCoworkError(cw.error);
          } else {
            const cwShared = cw.shared_rag_docs as SessionDocumentItem[] | undefined;
            if (Array.isArray(cwShared) && cwShared.length > 0) {
              setSharedDocs((prev) => {
                const seen = new Set(prev.map((d) => d.filename));
                return [...cwShared.filter((d) => !seen.has(d.filename)), ...prev];
              });
            }
            const cwAction = cw.action as CoworkActionItem | undefined;
            if (cwAction?.id) {
              setCoworkActions((prev) => [cwAction, ...prev.filter((a) => a.id !== cwAction.id)]);
            }
            setCoworkToast(coworkFeedback(cwAction));
            setTimeout(() => setCoworkToast(null), 5000);
          }
          return true;
        }
        const turnProvider: string | undefined =
          data.llm_provider ?? data.customer_turn?.llm_provider;
        const turnIsFallback = Boolean(
          data.is_fallback ??
            data.customer_turn?.is_fallback ??
            turnProvider === "local_rule_fallback"
        );
        setLlmFallbackActive(turnIsFallback);
        if (data.actual_providers && typeof data.actual_providers === "object") {
          setActualProviders(data.actual_providers as ActualProviders);
        }

        const docStatus: "confirmed" | "mismatch" | "referenced" | null =
          data.doc_verification_status === "confirmed" ||
          data.doc_verification_status === "mismatch" ||
          data.doc_verification_status === "referenced"
            ? data.doc_verification_status
            : null;
        const docDetail = (data.doc_verification_detail as DocVerificationDetail | null | undefined) ?? null;

        setTurns((prev) => [
          ...prev.filter((item) => item.optimistic_id !== optimisticId && item.streaming_id !== streamingId),
          {
            turn_index: data.trainee_turn.turn_index,
            speaker: "trainee",
            transcript: data.trainee_turn.transcript,
            detected_price_offer: data.trainee_turn.detected_price_offer,
            stt_latency_ms: data.trainee_turn.stt_latency_ms,
            doc_verification_status: docStatus,
            doc_verification_detail: docDetail,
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
        if (docStatus) {
          setLastDocStatus(docStatus);
        }
        if (docDetail) {
          setLastDocDetail(docDetail);
        }
        setLiveMood(data.live_mood_indicator || "guarded");

        if (data.call_ended) {
          setCallEnded(true);
          setCallOutcome(data.outcome || "completed");
        }

        processingTurnRef.current = false;
        setProcessingTurn(false);
        setStreamingReplyActive(false);
        setLiveDraft("");

        saveSample();
        if (!suppressOutput.current) void playVoice({
          text: data.customer_turn.transcript,
          audioBase64: data.customer_turn.audio_base64,
          mimeType: data.customer_turn.audio_mime_type,
          useBrowserFallback: data.customer_turn.use_browser_speech_fallback,
          languageCode: pinnedVoice?.language_code,
        });
        return true;
      };

      const abortController = new AbortController();
      streamAbortRef.current = abortController;
      let stalledOut = false;

      try {
        const post = (capture?: number) => apiFetch(`${API_BASE}/api/sessions/${sessionId}/turn/stream`, {
          method: "POST",
          headers: { Accept: "text/event-stream" },
          body: buildForm(capture),
          signal: abortController.signal,
        });
        let res = await post(opts.capture);
        if (opts.capture && res.status === 409 && res.headers.get("X-Voice-Retry") === "wav") {
          res = await post(0);
        }
        if (res.status === 401) {
          router.replace("/login");
          return false;
        }

        // Graceful fallback to non-streaming /turn if stream route unavailable or browser lacks ReadableStream
        if (res.status === 404 || res.status === 405 || !res.body) {
          return await submitNonStreamingFallback();
        }
        if (!res.ok) {
          throw new Error(await extractApiError(res, "Turn failed"));
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let buffer = "";
        let streamedText = "";
        let receivedDone = false;
        let receivedAudioChunk = false;
        let reconciledTraineeTurnIndex: number | null = null;

        // Clear any residual audio from previous turn before enqueueing new chunks
        if (!link) playerRef.current.stop();

        const handleSseEvent = (eventName: string, rawData: string) => {
          if (!rawData.trim()) return;
          let payload: Record<string, unknown>;
          try {
            payload = JSON.parse(rawData) as Record<string, unknown>;
          } catch {
            return;
          }

          if (eventName === "trainee_turn") {
            // Keep recognised mic delivery even when the buyer is interrupted.
            saveSample();
            if (link && opts.capture && typeof payload.transcript === "string") {
              link.confirm(opts.capture, payload.transcript);
            }
            const idx = Number(payload.turn_index ?? 0);
            reconciledTraineeTurnIndex = idx;
            const reconciled: TurnItem = {
              turn_index: idx,
              speaker: "trainee",
              transcript: String(payload.transcript ?? optimisticText),
              detected_price_offer: (payload.detected_price_offer as number | null | undefined) ?? null,
              stt_latency_ms: Number(payload.stt_latency_ms ?? 0),
            };
            setTurns((prev) => {
              const hasOpt = prev.some((item) => item.optimistic_id === optimisticId);
              if (hasOpt) {
                return prev.map((item) => (item.optimistic_id === optimisticId ? reconciled : item));
              }
              return [...prev, reconciled];
            });
            return;
          }

          if (eventName === "text_delta") {
            const delta = typeof payload.delta === "string" ? payload.delta : "";
            if (!delta) return;
            streamedText += delta;
            setStreamingReplyActive(true);
            const currentText = streamedText;
            setTurns((prev) => {
              const exists = prev.some((item) => item.streaming_id === streamingId);
              if (exists) {
                return prev.map((item) =>
                  item.streaming_id === streamingId ? { ...item, transcript: currentText } : item
                );
              }
              return [
                ...prev,
                {
                  turn_index: -Date.now() - 1,
                  speaker: "customer",
                  transcript: currentText,
                  streaming_id: streamingId,
                },
              ];
            });
            return;
          }

          if (eventName === "voice_frame") {
            receivedAudioChunk = true;
            if (link && voiceLink.current === link && payload.turn === link.turn &&
                !suppressOutput.current && !endingCallRef.current && typeof payload.audio === "string") {
              link.acceptFrame(link.turn, String(payload.text ?? ""), payload.audio, payload.first === true);
            }
            return;
          }
          if (eventName === "voice_delivered") {
            receivedAudioChunk = true;
            return;
          }
          if (eventName === "audio_chunk") {
            receivedAudioChunk = true;
            if (suppressOutput.current) return;
            playerRef.current.enqueueChunk({
              text: typeof payload.text === "string" ? payload.text : "",
              audioBase64: (payload.audio_base64 as string | null | undefined) ?? null,
              mimeType: typeof payload.audio_mime_type === "string" ? payload.audio_mime_type : undefined,
              useBrowserFallback: Boolean(payload.use_browser_speech_fallback),
              languageCode: pinnedVoice?.language_code,
            });
            return;
          }

          if (eventName === "cowork_command") {
            setTurns((prev) => prev.filter((item) => item.optimistic_id !== optimisticId));
            if (typeof payload.error === "string" && payload.error) {
              setCoworkError(payload.error);
            } else {
              const cwShared = payload.shared_rag_docs as SessionDocumentItem[] | undefined;
              if (Array.isArray(cwShared) && cwShared.length > 0) {
                setSharedDocs((prev) => {
                  const seen = new Set(prev.map((d) => d.filename));
                  return [...cwShared.filter((d) => !seen.has(d.filename)), ...prev];
                });
              }
              const cwAction = payload.action as CoworkActionItem | undefined;
              if (cwAction?.id) {
                setCoworkActions((prev) => [cwAction, ...prev.filter((a) => a.id !== cwAction.id)]);
              }
              setCoworkToast(coworkFeedback(cwAction));
              setTimeout(() => setCoworkToast(null), 5000);
            }
            return;
          }

          if (eventName === "done") {
            receivedDone = true;
            if (payload.cowork_intercepted) {
              setTurns((prev) => prev.filter((item) => item.optimistic_id !== optimisticId));
              return;
            }
            const ct = (payload.customer_turn || {}) as Record<string, unknown>;
            const turnProvider =
              typeof payload.llm_provider === "string"
                ? payload.llm_provider
                : typeof ct.llm_provider === "string"
                ? ct.llm_provider
                : undefined;
            const turnIsFallback = Boolean(
              payload.is_fallback ?? ct.is_fallback ?? turnProvider === "local_rule_fallback"
            );
            setLlmFallbackActive(turnIsFallback);
            if (payload.actual_providers && typeof payload.actual_providers === "object") {
              setActualProviders(payload.actual_providers as ActualProviders);
            }

            const docStatus: "confirmed" | "mismatch" | "referenced" | null =
              payload.doc_verification_status === "confirmed" ||
              payload.doc_verification_status === "mismatch" ||
              payload.doc_verification_status === "referenced"
                ? payload.doc_verification_status
                : null;
            const docDetail =
              (payload.doc_verification_detail as DocVerificationDetail | null | undefined) ?? null;

            const finalTranscript =
              typeof ct.transcript === "string" && ct.transcript.trim() ? ct.transcript : streamedText;
            const finalCustomerTurn: TurnItem = {
              turn_index: Number(ct.turn_index ?? 0),
              speaker: "customer",
              transcript: finalTranscript,
              llm_latency_ms: Number(ct.llm_latency_ms ?? 0),
              ttfa_ms: ct.ttfa_ms != null ? Number(ct.ttfa_ms) : undefined,
              tts_latency_ms: Number(ct.tts_latency_ms ?? 0),
              llm_provider: turnProvider,
              is_fallback: turnIsFallback,
              speculative_hit: Boolean(payload.speculative_hit),
            };
            if (docStatus) {
              setLastDocStatus(docStatus);
            }
            if (docDetail) {
              setLastDocDetail(docDetail);
            }

            setTurns((prev) => {
              const withoutOpt = prev.filter((item) => item.optimistic_id !== optimisticId);
              const targetTraineeIdx =
                reconciledTraineeTurnIndex !== null
                  ? reconciledTraineeTurnIndex
                  : [...withoutOpt].reverse().find((item) => item.speaker === "trainee")?.turn_index ?? null;
              const withDocOnTrainee =
                docStatus || docDetail
                  ? withoutOpt.map((item) =>
                      item.speaker === "trainee" &&
                      targetTraineeIdx !== null &&
                      item.turn_index === targetTraineeIdx
                        ? {
                            ...item,
                            doc_verification_status: docStatus,
                            doc_verification_detail: docDetail,
                          }
                        : item
                    )
                  : withoutOpt;
              const hasStream = withDocOnTrainee.some((item) => item.streaming_id === streamingId);
              if (hasStream) {
                return withDocOnTrainee.map((item) =>
                  item.streaming_id === streamingId ? finalCustomerTurn : item
                );
              }
              return [...withDocOnTrainee, finalCustomerTurn];
            });

            if (typeof payload.live_mood_indicator === "string") {
              setLiveMood(payload.live_mood_indicator);
            }
            if (typeof payload.coach_whisper === "string" && payload.coach_whisper.trim()) {
              setCoachWhisper(payload.coach_whisper.trim());
            }
            if (payload.call_ended) {
              finishVoiceReply.current = !!link && link === voiceLink.current && !suppressOutput.current;
              setCallEnded(true);
              setCallOutcome(typeof payload.outcome === "string" ? payload.outcome : "completed");
            }
            if (!suppressOutput.current && !receivedAudioChunk && finalTranscript.trim()) {
              playerRef.current.enqueueChunk({
                text: finalTranscript,
                useBrowserFallback: true,
                languageCode: pinnedVoice?.language_code,
              });
            }
          }
        };

        const processBuffer = (flushAll: boolean) => {
          buffer = buffer.replace(/\r\n/g, "\n");
          let sepIdx = buffer.indexOf("\n\n");
          while (sepIdx !== -1) {
            const rawBlock = buffer.slice(0, sepIdx);
            buffer = buffer.slice(sepIdx + 2);
            let eventName = "message";
            const dataLines: string[] = [];
            for (const line of rawBlock.split("\n")) {
              if (line.startsWith("event:")) {
                eventName = line.slice(6).trim();
              } else if (line.startsWith("data:")) {
                dataLines.push(line.slice(5).trimStart());
              }
            }
            if (dataLines.length > 0) {
              handleSseEvent(eventName, dataLines.join("\n"));
            }
            sepIdx = buffer.indexOf("\n\n");
          }
          if (flushAll && buffer.trim()) {
            let eventName = "message";
            const dataLines: string[] = [];
            for (const line of buffer.split("\n")) {
              if (line.startsWith("event:")) {
                eventName = line.slice(6).trim();
              } else if (line.startsWith("data:")) {
                dataLines.push(line.slice(5).trimStart());
              }
            }
            buffer = "";
            if (dataLines.length > 0) {
              handleSseEvent(eventName, dataLines.join("\n"));
            }
          }
        };

        const readWithWatchdog = async () => {
          let stallTimer: number | null = null;
          try {
            return await Promise.race([
              reader.read(),
              new Promise<never>((_, reject) => {
                stallTimer = window.setTimeout(() => {
                  stalledOut = true;
                  abortController.abort();
                  reject(new Error("Connection stalled waiting for customer reply. Please retry."));
                }, 25000);
              }),
            ]);
          } finally {
            if (stallTimer !== null) {
              window.clearTimeout(stallTimer);
            }
          }
        };

        while (true) {
          const { value, done } = await readWithWatchdog();
          if (done) {
            buffer += decoder.decode();
            processBuffer(true);
            break;
          }
          buffer += decoder.decode(value, { stream: true });
          processBuffer(false);
        }

        if (!receivedDone) {
          throw new Error("Stream ended before response completed.");
        }

        return true;
      } catch (err) {
        const isAbort =
          !stalledOut &&
          (abortController.signal.aborted ||
            (err instanceof DOMException && err.name === "AbortError"));
        if (isAbort) {
          setTurns(prev => prev.filter(item => item.optimistic_id !== optimisticId));
          // Preserve partial streamed customer text in transcript as an interrupted utterance
          setTurns((prev) =>
            prev.map((item) => {
              if (item.streaming_id !== streamingId) return item;
              const trimmed = item.transcript.trim();
              const needsDash = trimmed.length > 0 && !/[.!?—]$/.test(trimmed);
              return {
                ...item,
                streaming_id: undefined,
                transcript: needsDash ? `${trimmed}—` : trimmed,
              };
            })
          );
          return false;
        }
        // Roll back unfinished optimistic/streaming bubbles cleanly so failed turns don't leave ghost messages
        setTurns((prev) =>
          prev.filter((item) => item.optimistic_id !== optimisticId && item.streaming_id !== streamingId)
        );
        setErrorBanner(err instanceof Error ? err.message : "Error sending turn — check backend connection.");
        return false;
      } finally {
        if (streamAbortRef.current === abortController) {
          streamAbortRef.current = null;
          processingTurnRef.current = false;
          setProcessingTurn(false);
          setStreamingReplyActive(false);
          setLiveDraft("");
        }
      }
    },
    [callEnded, pinnedVoice?.language_code, pinnedVoice?.provider, playVoice, router, sessionId, silentDevVoice, submitCoworkVoiceResult, ttsMode]
  );

  const stopMicCapture = useCallback((abortWithoutSend = false) => {
    pttReleasedEarlyRef.current = true;
    setSpeculatingDraft(false);
    if (micMonitorRef.current) {
      micMonitorRef.current.stop();
      micMonitorRef.current = null;
    }
    setMicLevel(0);
    if (!isRecordingRef.current) return;
    if (browserSpeechRef.current) {
      const handle = browserSpeechRef.current;
      browserSpeechRef.current = null;
      isRecordingRef.current = false;
      setIsRecording(false);
      if (abortWithoutSend) {
        setLiveDraft("");
        handle.abort();
      } else {
        handle.stop();
      }
      return;
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      isRecordingRef.current = false;
      setIsRecording(false);
      if (abortWithoutSend) {
        mediaRecorderRef.current.onstop = null;
      }
      mediaRecorderRef.current.stop();
      if (abortWithoutSend && mediaStreamRef.current) {
        mediaStreamRef.current.getTracks().forEach((t) => t.stop());
        mediaStreamRef.current = null;
      }
      return;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
    isRecordingRef.current = false;
    setIsRecording(false);
  }, []);

  const interruptCustomerNow = useCallback((): boolean => {
    const wasPlaying = playerRef.current.isPlaying();
    const wasStreaming = streamAbortRef.current !== null;
    if (!wasPlaying && !wasStreaming) return false;
    if (wasPlaying) {
      stopVoicePlayback();
    }
    if (streamAbortRef.current) {
      const controller = streamAbortRef.current;
      streamAbortRef.current = null;
      controller.abort();
    }
    processingTurnRef.current = false;
    setProcessingTurn(false);
    setStreamingReplyActive(false);
    interruptedThisTurnRef.current = true;
    setInterruptedBanner(true);
    return true;
  }, [stopVoicePlayback]);

  // Ensure mic streams, ringback, ambience & recognition stop cleanly on unmount or call end
  useEffect(() => {
    return () => {
      autoListenActiveRef.current = false;
      ringbackHandleRef.current?.cancel();
      ringbackHandleRef.current = null;
      if (ambienceRef.current) {
        ambienceRef.current.stop();
        ambienceRef.current = null;
      }
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        try {
          window.speechSynthesis.cancel();
        } catch {
          // ignore
        }
      }
      if (streamAbortRef.current) {
        streamAbortRef.current.abort();
        streamAbortRef.current = null;
      }
      if (browserSpeechRef.current) {
        const h = browserSpeechRef.current;
        browserSpeechRef.current = null;
        h.abort();
      }
      if (micMonitorRef.current) {
        micMonitorRef.current.stop();
        micMonitorRef.current = null;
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
      autoListenActiveRef.current = false;
      setAutoListenActive(false);
      setDeadAirPromptVisible(false);
      ringbackHandleRef.current?.cancel();
      ringbackHandleRef.current = null;
      setIsRinging(false);
      if (ambienceRef.current?.isRunning()) {
        ambienceRef.current.stop();
        setLineAudioEnabled(false);
      }
      stopMicCapture(true);
    }
  }, [callEnded, stopMicCapture]);

  // Play authentic hang-up tone when callEnded transitions to true with callOutcome === "hung_up"
  useEffect(() => {
    if (loadingSession) return;
    if (!prevCallEndedRef.current && callEnded && callOutcome === "hung_up") {
      playHangupTone();
    }
    prevCallEndedRef.current = callEnded;
  }, [callEnded, callOutcome, loadingSession]);

  // A visual nudge keeps the buyer's pinned voice intact during long pauses.
  useEffect(() => {
    const lastTurn = turns.length > 0 ? turns[turns.length - 1] : null;
    const isIdle =
      !callEnded &&
      !loadingSession &&
      !isRinging &&
      !processingTurn &&
      !isRecording &&
      !isAiSpeaking &&
      !(isWebRTCActive && (webrtcStatus !== "live" || Boolean(webrtcCustomerInterim) || Boolean(liveDraft))) &&
      !(autoListenActive && duplexStatus === "Hearing you") &&
      lastTurn !== null &&
      lastTurn.speaker === "customer" &&
      !lastTurn.streaming_id &&
      lastTurn.turn_index >= 0;

    if (!isIdle) {
      setDeadAirPromptVisible(false);
      return;
    }

    if (deadAirFiredTurnRef.current === lastTurn.turn_index) {
      return;
    }

    const turnIdx = lastTurn.turn_index;
    const timer = window.setTimeout(() => {
      if (deadAirFiredTurnRef.current === turnIdx) return;
      deadAirFiredTurnRef.current = turnIdx;
      setDeadAirPromptVisible(true);
    }, 10000);

    return () => window.clearTimeout(timer);
  }, [
    callEnded,
    autoListenActive,
    duplexStatus,
    isAiSpeaking,
    isRecording,
    isRinging,
    isWebRTCActive,
    leadCard?.preferred_language,
    liveDraft,
    loadingSession,
    pinnedVoice?.language_code,
    processingTurn,
    turns,
    webrtcCustomerInterim,
    webrtcStatus,
  ]);

  const startMicCapture = useCallback(async () => {
    if (isWebRTCActive) return;
    if (autoListenActiveRef.current && sttCaptureMode === "server_audio") return;
    const canInterrupt = playerRef.current.isPlaying() || streamingReplyActive;
    if (isRecordingRef.current || callEnded || loadingSession) return;
    if (processingTurnRef.current && !canInterrupt) return;
    setErrorBanner(null);
    setSpeculatingDraft(false);
    setInterruptedBanner(false);
    setCustomerCutInBanner(false);
    customerInterruptedThisTurnRef.current = false;
    customerInterruptFiredRef.current = false;
    recordingStartTsRef.current = 0;
    lastSpeechAt.current = 0;
    currentWords.current = "";
    const noteSpeech = () => {
      lastSpeechAt.current = Date.now();
      recordingStartTsRef.current ||= lastSpeechAt.current;
    };
    pttReleasedEarlyRef.current = false;

    const currentUtteranceId = `utt-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    utteranceIdRef.current = currentUtteranceId;

    const isAuto = micMode === "auto";
    if (!isAuto) {
      interruptedThisTurnRef.current = interruptCustomerNow();
    } else {
      interruptedThisTurnRef.current = false;
    }

    if (sttCaptureMode === "browser_free") {
      const handle = startBrowserSpeechCapture(
        leadCard?.preferred_language || "hinglish",
        (interim) => { currentWords.current = interim; noteSpeech(); setLiveDraft(interim); },
        (finalText) => {
          isRecordingRef.current = false;
          browserSpeechRef.current = null;
          setIsRecording(false);
          setSpeculatingDraft(false);
          setLiveDraft("");
          const uttId = utteranceIdRef.current;
          utteranceIdRef.current = null;
          if (finalText.trim()) {
            void submitTurnToBackend({
              transcript: finalText.trim(),
              interrupted: !customerInterruptedThisTurnRef.current && interruptedThisTurnRef.current,
              customerInterruptedTrainee: customerInterruptedThisTurnRef.current,
              utteranceId: uttId,
            });
            customerInterruptedThisTurnRef.current = false;
            turnsSinceCustomerInterruptRef.current += 1;
          } else if (!autoListenActiveRef.current) {
            setErrorBanner("Didn't catch any speech — hold while speaking, switch to Tap/Auto, or type below.");
          }
        },
        (errMsg) => {
          setErrorBanner(errMsg);
          isRecordingRef.current = false;
          browserSpeechRef.current = null;
          setIsRecording(false);
          setSpeculatingDraft(false);
          setLiveDraft("");
          if (autoListenActiveRef.current) {
            autoListenActiveRef.current = false;
            setAutoListenActive(false);
          }
        },
        {
          microPauseMs: 450,
          autoSendPauseMs: isAuto ? 1100 : undefined,
          minWordsForMicroPause: 4,
          onSpeechActivity: () => {
            if (isAuto && playerRef.current.isPlaying()) {
              interruptedThisTurnRef.current = true;
              stopVoicePlayback();
            }
          },
          onMicroPause: (partialText) => {
            setSpeculatingDraft(true);
            void speculateTurn(sessionId, {
              utterance_id: currentUtteranceId,
              partial_transcript: partialText,
              is_micro_pause: true,
            });
          },
        }
      );
      if (handle) {
        browserSpeechRef.current = handle;
        isRecordingRef.current = true;
        setIsRecording(true);
        if (pttReleasedEarlyRef.current && !isAuto) {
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
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      if (pttReleasedEarlyRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      mediaStreamRef.current = stream;
      const mimeType = pickSupportedAudioMimeType();
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      audioChunksRef.current = [];
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) audioChunksRef.current.push(e.data);
      };
      mediaRecorderRef.current = recorder;
      let speechEpoch = 0;
      let lastSpeculatedEpoch = -1;
      let lastSpeculatedText = "";
      let speculateCount = 0;
      let speculateInFlight = false;

      recorder.onstop = () => {
        if (micMonitorRef.current) {
          micMonitorRef.current.stop();
          micMonitorRef.current = null;
        }
        setMicLevel(0);
        setSpeculatingDraft(false);
        stream.getTracks().forEach((t) => t.stop());
        if (mediaStreamRef.current === stream) mediaStreamRef.current = null;
        const blob = new Blob(audioChunksRef.current, { type: recorder.mimeType || mimeType || "audio/webm" });
        const uttId = utteranceIdRef.current;
        utteranceIdRef.current = null;
        isRecordingRef.current = false;
        mediaRecorderRef.current = null;
        setIsRecording(false);
        setLiveDraft("");

        const canReuseSpeculatedTranscript =
          Boolean(lastSpeculatedText.trim()) && speechEpoch === lastSpeculatedEpoch;

        if (canReuseSpeculatedTranscript) {
          void submitTurnToBackend({
            transcript: lastSpeculatedText.trim(),
            reviewBlob: blob,
            utteranceId: uttId,
            interrupted: !customerInterruptedThisTurnRef.current && interruptedThisTurnRef.current,
            customerInterruptedTrainee: customerInterruptedThisTurnRef.current,
          }).finally(() => {
            customerInterruptedThisTurnRef.current = false;
            turnsSinceCustomerInterruptRef.current += 1;
          });
        } else if (blob.size > 400) {
          setTranscribingAudio(true);
          void submitTurnToBackend({
            audioBlob: blob,
            utteranceId: uttId,
            interrupted: !customerInterruptedThisTurnRef.current && interruptedThisTurnRef.current,
            customerInterruptedTrainee: customerInterruptedThisTurnRef.current,
          }).finally(() => {
            setTranscribingAudio(false);
            customerInterruptedThisTurnRef.current = false;
            turnsSinceCustomerInterruptRef.current += 1;
          });
        } else if (!autoListenActiveRef.current) {
          setErrorBanner("Recording was too short — speak clearly and try again.");
        }
      };

      recorder.start(250);
      isRecordingRef.current = true;
      setIsRecording(true);
      micMonitorRef.current = startMicLevelMonitor(stream, {
        onLevel: (lvl) => setMicLevel(lvl),
        microPauseMs: 480,
        autoSendSilenceMs: isAuto ? 1450 : undefined,
        currentTranscript: () => speechEpoch === lastSpeculatedEpoch ? lastSpeculatedText : "",
        onSpeechDetected: () => {
          noteSpeech();
          speechEpoch += 1;
          if (isAuto && playerRef.current.isPlaying()) {
            interruptedThisTurnRef.current = true;
            stopVoicePlayback();
          }
        },
        onSpeechActivity: () => {
          noteSpeech();
          speechEpoch += 1;
        },
        onMicroPause: () => {
          if (
            speculateInFlight ||
            speculateCount >= 2 ||
            !isRecordingRef.current ||
            audioChunksRef.current.length < 4
          ) {
            return;
          }
          const epochAtSend = speechEpoch;
          const partialBlob = new Blob(audioChunksRef.current, {
            type: recorder.mimeType || mimeType || "audio/webm",
          });
          if (partialBlob.size < 1200) return;
          speculateInFlight = true;
          speculateCount += 1;
          setSpeculatingDraft(true);
          void speculateTurn(sessionId, {
            utterance_id: currentUtteranceId,
            audio_file: partialBlob,
            is_micro_pause: true,
            replace_rolling: true,
          })
            .then((res) => {
              if (!isRecordingRef.current || utteranceIdRef.current !== currentUtteranceId || !res?.rolling_transcript?.trim()) return;
              lastSpeculatedText = res.rolling_transcript.trim();
              lastSpeculatedEpoch = epochAtSend;
              currentWords.current = lastSpeculatedText;
              setLiveDraft(lastSpeculatedText);
            })
            .finally(() => {
              speculateInFlight = false;
            });
        },
        onSilenceAfterSpeech: () => {
          if (isAuto && isRecordingRef.current) {
            stopMicCapture(false);
          }
        },
      });
    } catch {
      if (micMonitorRef.current) {
        micMonitorRef.current.stop();
        micMonitorRef.current = null;
      }
      setMicLevel(0);
      isRecordingRef.current = false;
      setIsRecording(false);
      setErrorBanner("Microphone permission denied or unavailable. Check browser permissions or type below.");
    }
  }, [
    callEnded,
    interruptCustomerNow,
    isWebRTCActive,
    leadCard?.preferred_language,
    loadingSession,
    micMode,
    sessionId,
    stopMicCapture,
    stopVoicePlayback,
    sttCaptureMode,
    streamingReplyActive,
    submitTurnToBackend,
  ]);

  // Non-overlapping Customer Interrupt: cuts in ONLY when trainee rambles while recording (never while AI is speaking/processing)
  useEffect(() => {
    if (!allowCustomerInterrupts || !isRecording || isAiSpeaking || processingTurn || callEnded) return;
    if (customerInterruptFiredRef.current) return;
    if (turnsSinceCustomerInterruptRef.current < 2) return;

    const thresholdSec = getCustomerInterruptThresholdSec(liveMood);
    const id = window.setInterval(() => {
      if (!isRecordingRef.current || processingTurnRef.current || playerRef.current.isPlaying()) return;
      if (customerInterruptFiredRef.current) return;
      const elapsedSec = (Date.now() - recordingStartTsRef.current) / 1000;
      if (shouldCutIn(currentWords.current, elapsedSec, thresholdSec, Date.now() - lastSpeechAt.current < 400)) {
        customerInterruptFiredRef.current = true;
        customerInterruptedThisTurnRef.current = true;
        interruptedThisTurnRef.current = false;
        turnsSinceCustomerInterruptRef.current = 0;
        setCustomerCutInBanner(true);
        stopMicCapture(false);
      }
    }, 350);
    return () => window.clearInterval(id);
  }, [allowCustomerInterrupts, callEnded, isAiSpeaking, isRecording, liveMood, processingTurn, stopMicCapture]);

  // Keep the input graph alive across response renders and changing buyer mood.
  const duplexActions = useRef({ submitTurnToBackend, allowCustomerInterrupts, liveMood });
  useEffect(() => {
    duplexActions.current = { submitTurnToBackend, allowCustomerInterrupts, liveMood };
  }, [submitTurnToBackend, allowCustomerInterrupts, liveMood]);

  // Native Gemini Live 1 & Duplex 1 Browser WebRTC lifecycle
  useEffect(() => {
    if (!isWebRTCActive || !nativeRequested || isRinging || loadingSession || callEnded || endingCall) {
      return;
    }

    const modeOverride =
      providerModeInfo?.id === "gemini_duplex_webrtc"
        ? "gemini_duplex_webrtc"
        : "gemini_live_webrtc";

    const client = new GeminiLiveWebRTCClient(
      sessionId,
      {
        onReview: reviewEnabled.current ? (blob) => {
          if (reviewEnabled.current) samples.current = keepTurn(samples.current, blob);
        } : undefined,
        onReviewUnavailable: () => {
          setErrorBanner("Live delivery recording is unavailable. The call can continue with transcript feedback.");
        },
        onStatus: (st) => {
          if (webrtcClientRef.current === client) setWebrtcStatus(st);
        },
        onAiSpeakingChange: (speaking) => {
          setIsAiSpeaking(speaking);
        },
        onInterimTranscript: (speaker, text) => {
          if (speaker === "trainee") {
            setLiveDraft(text);
          } else {
            setWebrtcCustomerInterim(text);
          }
        },
        onFinalizedTurn: (synced) => {
          if (synced.speaker === "trainee") {
            setLiveDraft("");
          } else {
            setWebrtcCustomerInterim("");
          }
          setTurns((prev) => {
            const syncedTurn: TurnItem = {
              turn_index: synced.turn_index,
              speaker: synced.speaker,
              transcript: synced.transcript,
              doc_verification_status: synced.doc_verification_status ?? null,
              doc_verification_detail: synced.doc_verification_detail ?? null,
            };
            const existingIdx = prev.findIndex((t) => t.turn_index === synced.turn_index);
            if (existingIdx !== -1) {
              return prev.map((t, idx) => (idx === existingIdx ? { ...t, ...syncedTurn } : t));
            }
            return [...prev, syncedTurn];
          });
          setLiveMood(synced.live_mood_indicator);
          setCoachWhisper(synced.coach_whisper);
          setActualProviders(synced.actual_providers);
          if (synced.doc_verification_status) {
            setLastDocStatus(synced.doc_verification_status);
            setLastDocDetail(synced.doc_verification_detail ?? null);
          }
          if (synced.call_ended) {
            setCallEnded(true);
            setCallOutcome(synced.outcome);
          }
        },
        onQuotaOrError: (msg, _quota, recoverable) => {
          if (webrtcClientRef.current !== client || switchPending.current) return;
          if (recoverable && backupEnabled && modeOverride === "gemini_live_webrtc") {
            void switchVoice(true);
          } else {
            setWebrtcErrorNote(msg);
          }
        },
      },
      modeOverride
    );

    if (webrtcMutedRef.current) {
      client.setMuted(true);
    }
    webrtcClientRef.current = client;
    void client.start();

    return () => {
      if (webrtcClientRef.current === client) {
        webrtcClientRef.current = null;
      }
      setWebrtcCustomerInterim("");
      void client.close();
    };
  }, [isWebRTCActive, nativeRequested, isRinging, loadingSession, callEnded, endingCall, sessionId, providerModeInfo?.id]);

  const toggleAuto = () => {
    if (isWebRTCActive) return;
    const enabled = !autoListenActiveRef.current;
    if (enabled) setDuplexStatus("Starting");
    autoListenActiveRef.current = enabled;
    setAutoListenActive(enabled);
    if (!enabled && isRecordingRef.current) stopMicCapture(true);
  };

  useEffect(() => {
    if (isWebRTCActive || loadingSession || endingCall || !autoListenActive || sttCaptureMode !== "server_audio" || micMode !== "auto" ||
        callEnded || coworkListening || isRecording) return;
    const controller = new AbortController();
    const { signal } = controller;
    const player = playerRef.current;
    let context: AudioContext | undefined;
    let stream: MediaStream | undefined;
    let duplex: Duplex | undefined;
    const stop = () => {
      if (signal.aborted) return;
      controller.abort();
      duplex?.close();
      voiceLink.current?.close();
      voiceLink.current = null;
      player.disablePCM(finishVoiceReply.current);
      finishVoiceReply.current = false;
      stream?.getTracks().forEach(track => track.stop());
      if (context) void context.close();
    };
    const disable = () => {
      stop();
      autoListenActiveRef.current = false;
      setAutoListenActive(false);
    };
    const failed = () => {
      if (signal.aborted) return;
      disable();
      setErrorBanner("Auto voice stopped. Check microphone access or try Tap mode.");
    };
    const visibility = () => { if (document.hidden) disable(); };
    document.addEventListener("visibilitychange", visibility, { signal });
    window.addEventListener("pagehide", disable, { signal });

    // Wait for the previous SSE turn to persist. Never cancel a writer just to mute it.
    let queue = Promise.resolve();
    const start = async () => {
      setDuplexStatus("Starting");
      setErrorBanner(null);
      const ctx = context = new AudioContext();
      const endpoint = new URL(API_BASE + "/api/sessions/" + sessionId + "/voice", location.href);
      endpoint.protocol = endpoint.protocol === "https:" ? "wss:" : "ws:";
      player.enablePCM();
      const streamLink = voiceLink.current = new LiveVoice(endpoint.href, ctx.sampleRate, (text, data) => {
        if (!signal.aborted && !suppressOutput.current && !endingCallRef.current) player.enqueuePCM(text, data);
      });
      // Connect immediately on mic permission, even on a cold worklet cache.
      await Promise.all([ctx.resume(), prepareInput(ctx)]);
      if (signal.aborted) return;
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 }
      });
      if (signal.aborted) { stream.getTracks().forEach(track => track.stop()); return; }
      stream.getAudioTracks()[0].onended = failed;
      duplex = new Duplex(ctx.sampleRate, {
        stream: streamLink,
        early: (capture, frames, interrupted) => {
          if (!streamLink.channel || processingTurnRef.current || !autoListenActiveRef.current ||
              endingCallRef.current || signal.aborted) return false;
          const audioBlob = encodeWav16BitMono(downsampleTo16k(frames, ctx.sampleRate));
          turnsSinceCustomerInterruptRef.current++;
          setInterruptedBanner(interrupted);
          void duplexActions.current.submitTurnToBackend({ capture, audioBlob, interrupted });
          return true;
        },
        playback: () => player.isPlaying() ? player.playingText : null,
        duck: active => player.duck(active),
        interrupt: () => {
          suppressOutput.current = true;
          stopVoicePlayback();
        },
        hold: () => player.holdOverlap(),
        recognize: async (frames, prewarm, requestSignal) => {
          const response = await speculateTurn(sessionId, {
            utterance_id: crypto.randomUUID(), is_micro_pause: prewarm && !processingTurnRef.current, replace_rolling: true,
            audio_file: encodeWav16BitMono(downsampleTo16k(frames, ctx.sampleRate)),
            signal: AbortSignal.any([signal, requestSignal, AbortSignal.timeout(12000)]),
          });
          if (!response) throw new Error("Transcription unavailable");
          return response.rolling_transcript;
        },
        pause: text => Math.min(endPauseMs(text, 850), /[?!।]$/.test(text) ? 650 : 1950),
        cutIn: (text, elapsed) => {
          const actions = duplexActions.current;
          return actions.allowCustomerInterrupts && !processingTurnRef.current && !player.isPlaying() &&
            turnsSinceCustomerInterruptRef.current >= 2 &&
            shouldCutIn(text, elapsed, getCustomerInterruptThresholdSec(actions.liveMood), true);
        },
        send: (transcript, interrupted, customerInterruptedTrainee, frames) => {
          queue = queue.then(async () => {
            while (!signal.aborted && processingTurnRef.current) {
              await new Promise(resolve => setTimeout(resolve, 50));
            }
            if (signal.aborted || !autoListenActiveRef.current) return;
            if (customerInterruptedTrainee) {
              turnsSinceCustomerInterruptRef.current = 0;
              setCustomerCutInBanner(true);
            } else turnsSinceCustomerInterruptRef.current++;
            setInterruptedBanner(interrupted && !COWORK_WAKE_RE.test(transcript));
            const reviewBlob = reviewEnabled.current ? encodeWav16BitMono(downsampleTo16k(frames, ctx.sampleRate)) : undefined;
            await duplexActions.current.submitTurnToBackend({ transcript, interrupted, customerInterruptedTrainee, reviewBlob });
          }).catch(failed);
        },
        status: setDuplexStatus,
        error: () => setErrorBanner("Couldn’t transcribe that. Please repeat or switch to Tap mode."),
      });
      connectInput(ctx, stream, duplex, failed);
      if (!signal.aborted) setDuplexStatus("Listening");
    };
    void start().catch(failed);
    return stop;
  }, [isWebRTCActive, endingCall, autoListenActive, sttCaptureMode, micMode, callEnded, loadingSession, coworkListening, isRecording, sessionId, stopVoicePlayback]);

  // Browser recognition owns its microphone and cannot guarantee echo cancellation.
  useEffect(() => {
    if (isWebRTCActive || loadingSession || sttCaptureMode !== "browser_free" || !autoListenActive || micMode !== "auto" || callEnded) return;
    if (processingTurn || isAiSpeaking || isRecording) return;
    const timer = window.setTimeout(() => {
      if (autoListenActiveRef.current && !isRecordingRef.current && !processingTurnRef.current && !playerRef.current.isPlaying()) {
        void startMicCapture();
      }
    }, 450);
    return () => window.clearTimeout(timer);
  }, [isWebRTCActive, sttCaptureMode, autoListenActive, callEnded, isAiSpeaking, isRecording, loadingSession, micMode, processingTurn, startMicCapture]);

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
      if (isWebRTCActive) return;
      if (e.code !== "Space" || e.repeat) return;
      if (isInteractiveEl(e.target)) return;
      if (micMode === "ptt") {
        e.preventDefault();
        void startMicCapture();
      }
    };
    const onKeyUp = (e: KeyboardEvent) => {
      if (isWebRTCActive) return;
      if (e.code !== "Space") return;
      if (isInteractiveEl(e.target) && !isRecordingRef.current) return;
      if (micMode === "ptt") {
        e.preventDefault();
        stopMicCapture();
      }
    };
    const onBlur = () => {
      if (!isWebRTCActive && micMode === "ptt" && isRecordingRef.current) {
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
  }, [isWebRTCActive, micMode, showSidebarMobile, startMicCapture, stopMicCapture]);

  async function handleQuickMove(promptText: string) {
    const trimmed = promptText.trim();
    const canInterrupt = playerRef.current.isPlaying() || streamingReplyActive;
    if (!trimmed || (processingTurnRef.current && !canInterrupt) || callEnded || loadingSession) return;
    interruptCustomerNow();
    setInterruptedBanner(false);
    if (isWebRTCActive && !COWORK_WAKE_RE.test(trimmed)) {
      try {
        if (await webrtcClientRef.current?.sendImmediateText(trimmed)) return;
      } catch {
        // An uncertain send must never trigger a second buyer over HTTP.
      }
      setWebrtcErrorNote(providerModeInfo?.id === "gemini_duplex_webrtc"
        ? "Duplex takes speech only. Switch to B1 for typed turns."
        : "Text was not confirmed. Connect the mic or switch to B1 before trying again.");
      return;
    }
    // Quick-move clicks stop local audio cleanly without stacking phantom voice-barge-in penalties
    await submitTurnToBackend({ transcript: trimmed, interrupted: false });
  }

  async function handleTextSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = textInput.trim();
    const canInterrupt = playerRef.current.isPlaying() || streamingReplyActive;
    if (!trimmed || (processingTurnRef.current && !canInterrupt) || callEnded) return;
    interruptCustomerNow();
    setInterruptedBanner(false);
    setTextInput("");
    if (isWebRTCActive && !COWORK_WAKE_RE.test(trimmed)) {
      try {
        if (await webrtcClientRef.current?.sendImmediateText(trimmed)) return;
      } catch {
        // An uncertain send must never trigger a second buyer over HTTP.
      }
      setWebrtcErrorNote(providerModeInfo?.id === "gemini_duplex_webrtc"
        ? "Duplex takes speech only. Switch to B1 for typed turns."
        : "Text was not confirmed. Connect the mic or switch to B1 before trying again.");
      setTextInput(trimmed);
      return;
    }
    // Typed turns stop local audio cleanly without stacking phantom voice-barge-in penalties
    const ok = await submitTurnToBackend({ transcript: trimmed, interrupted: false });
    if (!ok) {
      // Restore draft so user does not lose their typed pitch on network/backend error
      setTextInput((current) => current || trimmed);
    }
  }

  function toggleNativeMic() {
    if (!nativeRequested) {
      stopVoicePlayback();
      setNativeRequested(true);
      return;
    }
    const next = !webrtcMutedRef.current;
    webrtcMutedRef.current = next;
    setWebrtcMuted(next);
    webrtcClientRef.current?.setMuted(next);
  }

  async function switchVoice(automatic = false) {
    if (switchPending.current || endingCallRef.current || callEnded) return;
    const signal = callLifetime.current?.signal;
    if (!signal || signal.aborted) return;
    const wasMuted = webrtcMutedRef.current || coworkListeningRef.current;
    switchPending.current = true;
    setSwitchingVoice(true);
    if (automatic) setBackupNotice("Live connection lost. Switching to Gemini + Sarvam…");
    try {
      const client = webrtcClientRef.current;
      const synced = await client?.close();
      if (signal.aborted) return;
      webrtcClientRef.current = null;
      setNativeRequested(false);
      setWebrtcStatus(null);
      setWebrtcCustomerInterim("");
      setLiveDraft("");
      autoListenActiveRef.current = false;
      setAutoListenActive(false);
      setMicMode("toggle");
      const response = await apiFetch(API_BASE + "/api/sessions/" + sessionId + "/live-webrtc/fallback", {
        method: "POST", signal: AbortSignal.any([signal, AbortSignal.timeout(12000)]),
      });
      if (!response.ok) throw new Error("Switch failed. Check your connection and retry, or reload the call.");
      const result: {pinned_voice: PinnedVoice; provider_mode_info: ProviderModeInfo} = await response.json();
      if (signal.aborted) return;
      setPinnedVoice(result.pinned_voice);
      setSilentDevVoice(result.pinned_voice.provider === "browser_fallback");
      setProviderModeInfo(result.provider_mode_info);
      setActualProviders(null);
      setWebrtcFallbackToCascaded(true);
      setWebrtcErrorNote(null);
      if (synced === false) setErrorBanner("Some live words could not be saved. The debrief may be incomplete.");
      // Include the last fragment drained during close. A refresh failure cannot undo the switch.
      const snapshot = await fetchSessionState(sessionId).catch(() => null);
      if (signal.aborted) return;
      if (snapshot?.turns) setTurns(snapshot.turns);
      if (automatic) {
        const resume = mayResumeMic({
          automatic, synced: synced === true, hidden: document.hidden,
          muted: wasMuted || webrtcMutedRef.current, cowork: coworkListeningRef.current,
          sarvam: result.pinned_voice.provider === "sarvam", ended: endingCallRef.current || callEnded,
        });
        setBackupNotice(resume ? "Gemini + Sarvam took over. Continue with the same buyer." :
          "Backup selected. Your microphone is off.");
        if (resume) {
          setSttCaptureMode("server_audio");
          setMicMode("auto");
          setDuplexStatus("Starting");
          autoListenActiveRef.current = true;
          setAutoListenActive(true);
        }
      }
    } catch (err) {
      if (signal.aborted) return;
      setBackupNotice("");
      setWebrtcErrorNote(err instanceof Error ? err.message : "Could not switch voice. Please retry.");
    } finally {
      switchPending.current = false;
      setSwitchingVoice(false);
    }
  }

  async function handleEndAndDebrief() {
    if (endingCallRef.current || switchPending.current) return;
    endingCallRef.current = true;
    setEndingCall(true);
    setErrorBanner(null);
    suppressOutput.current = true;
    autoListenActiveRef.current = false;
    setAutoListenActive(false);
    ringbackHandleRef.current?.cancel();
    stopMicCapture(true);
    stopVoicePlayback();
    try {
      const liveClient = webrtcClientRef.current;
      webrtcClientRef.current = null;
      const saved = await liveClient?.close();
      setNativeRequested(false);
      if (saved === false) {
        setWebrtcStatus("closed");
        throw new Error("Some words could not be saved. Select End again to review the saved turns.");
      }
      // Let an in-flight turn commit before the debrief reads the transcript.
      const deadline = Date.now() + 12000;
      while (processingTurnRef.current && Date.now() < deadline) {
        await new Promise(resolve => setTimeout(resolve, 50));
      }
      const joins: number[] = [];
      const wav = reviewEnabled.current ? await deliveryWav(samples.current, joins).catch(() => "") : undefined;
      await endSession(sessionId, wav, joins);
      samples.current = [];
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

  const nativeUnavailable = callEnded || loadingSession || endingCall || isRinging || coworkListening || switchingVoice ||
    (nativeRequested && (webrtcStatus === "error" || webrtcStatus === "closed"));
  const allowText = !isWebRTCActive || (providerModeInfo?.id === "gemini_live_webrtc" &&
    (webrtcStatus === "live" || webrtcStatus === "muted"));
  const lineState = !nativeRequested ? "Mic off" : webrtcStatus === "live" ? "Listening" :
    webrtcStatus === "muted" ? "Mic muted" : webrtcStatus === "closed" || webrtcStatus === "error"
      ? "Disconnected" : "Connecting…";
  const nativeAction = !nativeRequested ? "Connect mic" : webrtcMuted ? "Unmute mic" : "Mute mic";
  const firstName = leadCard?.full_name?.split(" ")[0] || "Prospect";
  const isPinnedBrowserVoice = pinnedVoice?.provider === "browser_fallback";
  const canInterruptNow = (isAiSpeaking || streamingReplyActive) && !isRecording && !callEnded;

  return (
    <div data-voice={callEnded ? "ended" : isRinging ? "ringing" : coworkListening ? "cowork" : isRecording ? "recording" : isAiSpeaking ? "speaking" : "ready"} className="buyer-call flex h-[100dvh] flex-col overflow-hidden bg-[#060d1a]">
      {/* Slim Top Call Bar */}
      <header className="surface-elevated flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-2 border-x-0 border-t-0 border-b border-sky-200/15 bg-[#060d1a]/88 px-3 py-2 sm:h-14 sm:flex-nowrap sm:gap-3 sm:px-6 sm:py-0">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            href="/"
            aria-label="Back to Home"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-sky-200/[0.18] bg-white/[0.03] text-zinc-400 transition hover:bg-white/[0.08] hover:text-white"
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

        <div className="flex shrink-0 flex-wrap items-center gap-1.5 sm:gap-2">
          <div
            role="group"
            aria-label="Call view layout"
            className="inline-flex rounded-xl border border-sky-200/[0.18] bg-white/[0.03] p-0.5 text-[11px]"
          >
            <button
              type="button"
              aria-pressed={viewMode === "full"}
              onClick={() => setViewMode("full")}
              className={`rounded-lg px-2 py-1 font-medium transition sm:px-2.5 ${
                viewMode === "full"
                  ? "bg-white/[0.12] text-white"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              <span className="sm:hidden">Stage</span>
              <span className="hidden sm:inline">Full Stage</span>
            </button>
            <button
              type="button"
              aria-pressed={viewMode === "phone"}
              onClick={() => setViewMode("phone")}
              className={`rounded-lg px-2 py-1 font-medium transition sm:px-2.5 ${
                viewMode === "phone"
                  ? "bg-sky-400/25 text-violet-100"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              <span className="sm:hidden">Phone</span>
              <span className="hidden sm:inline">Phone View</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => setShowCalcDrawer(true)}
            title="Open Deal Calculator (Discount, GST, EMI, ROI)"
            className="hidden rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-200 transition hover:bg-emerald-500/20 sm:inline-flex"
          >
            Deal Calc
          </button>

          <button
            type="button"
            aria-pressed={coachWhisperEnabled}
            onClick={() => setCoachWhisperEnabled((v) => !v)}
            title="Toggle real-time skill coaching hint"
            className={`hidden rounded-xl border px-3 py-1.5 text-xs font-medium transition sm:inline-flex sm:items-center sm:gap-1.5 ${
              coachWhisperEnabled
                ? "border-sky-300/40 bg-sky-400/15 text-sky-100"
                : "border-sky-200/[0.18] bg-white/[0.03] text-zinc-400 hover:text-zinc-200"
            }`}
          >
            Coach: {coachWhisperEnabled ? "ON" : "OFF"}
          </button>

          <button
            type="button"
            aria-expanded={showSidebarMobile}
            onClick={() => setShowSidebarMobile((v) => !v)}
            className="rounded-xl border border-sky-200/[0.18] bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-300 transition hover:bg-white/[0.08] lg:hidden"
          >
            {showSidebarMobile ? "Hide Info" : "Lead Info"}
          </button>

          <button
            type="button"
            disabled={endingCall || loadingSession}
            onClick={handleEndAndDebrief}
            className="inline-flex items-center gap-1.5 rounded-xl bg-rose-500/90 px-2.5 py-1.5 text-xs font-semibold text-white shadow-lg shadow-rose-950/40 transition hover:bg-rose-500 active:scale-[0.98] disabled:opacity-50 sm:px-3.5 sm:py-2"
          >
            <svg className="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M10.68 13.31a16 16 0 003.41 2.6l1.27-1.27a2 2 0 012.11-.45 12.84 12.84 0 002.81.7 2 2 0 011.72 2v3a2 2 0 01-2.18 2 19.79 19.79 0 01-8.63-3.07 19.42 19.42 0 01-3.33-2.67m-2.67-3.34a19.79 19.79 0 01-3.07-8.63A2 2 0 014.11 2h3a2 2 0 012 1.72 12.84 12.84 0 00.7 2.81 2 2 0 01-.45 2.11L8.09 9.91" />
              <line x1="22" y1="2" x2="2" y2="22" />
            </svg>
            {endingCall ? "Analyzing..." : callEnded ? "View Debrief" : "End Call"}
          </button>
        </div>
      </header>

      {/* Always-visible AI Provider Mode Strip */}
      <div className="shrink-0 border-b border-sky-200/10 bg-[#050b16]/85 px-3 py-1.5 sm:px-6">
        <ProviderModeBadge
          modeInfo={providerModeInfo}
          actualProviders={actualProviders}
          webrtcStatus={isWebRTCActive ? webrtcStatus : null}
          isFallback={llmFallbackActive || webrtcFallbackToCascaded}
          variant="strip"
        />
      </div>

      {isWebRTCActive && !nativeRequested && !webrtcErrorNote && !callEnded && !endingCall && !loadingSession && (
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-sky-200/15 bg-sky-950/60 px-4 py-2 text-xs text-sky-100 sm:px-6" role="status">
          <div className="min-w-0 flex-1 leading-relaxed">
            Google processes live audio. PitchCraft saves the transcript.
            {providerModeInfo?.id === "gemini_live_webrtc" && (
              <label className="mt-1 flex cursor-pointer items-center gap-2 text-sky-200">
                <input type="checkbox" className="accent-sky-300" checked={backupEnabled}
                  disabled={switchingVoice} onChange={event => setBackupEnabled(event.target.checked)} />
                Use Gemini + Sarvam for audio if Live disconnects
              </label>
            )}
          </div>
          <div className="flex gap-2">
            <button type="button" className="rounded-lg px-2 py-2 text-sky-200 hover:bg-white/10" onClick={() => void switchVoice()} disabled={switchingVoice || isRinging}>Use B1 · Sarvam</button>
          </div>
        </div>
      )}
      {backupNotice && !callEnded && (
        <div role="status" className="flex shrink-0 items-center justify-between gap-3 border-b border-teal-300/20 bg-teal-950/60 px-4 py-2 text-xs text-teal-100">
          {backupNotice}
          {!switchingVoice && <button type="button" className="px-2 underline" onClick={() => setBackupNotice("")}>Dismiss</button>}
        </div>
      )}
      {webrtcErrorNote && (
        <div
          role="alert"
          aria-live="polite"
          className="shrink-0 border-b border-amber-400/35 bg-amber-500/14 px-3 py-2 text-xs text-amber-100 sm:px-6"
        >
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex min-w-0 items-center gap-2">
              <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-amber-300" />
              <span className="font-medium">{webrtcErrorNote}</span>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                onClick={() => void switchVoice()}
                disabled={switchingVoice || endingCall || callEnded}
                className="rounded-xl border border-amber-300/50 bg-amber-400/20 px-3 py-1 text-[11px] font-semibold text-amber-50 transition hover:bg-amber-400/35"
              >
                {switchingVoice ? "Switching…" : "Switch to B1 · Sarvam / browser"}
              </button>
              <button
                type="button"
                aria-label="Dismiss WebRTC warning"
                onClick={() => { if (webrtcStatus === "closed" || webrtcStatus === "error") setNativeRequested(false); setWebrtcErrorNote(null); }}
                className="px-1 text-amber-200 hover:text-white"
              >
                ✕
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Main Split Workspace */}
      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        {/* Center Call Stage */}
        {viewMode === "phone" ? (
          <section className="phone-stage flex min-w-0 flex-1 items-center justify-center overflow-y-auto bg-[radial-gradient(circle_at_top,rgba(56,189,248,0.12),transparent_55%)] px-4 py-6">
            <div className="phone-card surface-elevated flex w-full max-w-sm flex-col items-center rounded-[2.5rem] px-6 py-7">
              {/* Top Phone Status */}
              <div className="flex w-full items-center justify-between text-[11px] text-zinc-400">
                <span className="inline-flex items-center gap-1.5 font-medium">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      callEnded
                        ? "bg-rose-500"
                        : isRinging
                        ? "animate-ping bg-amber-400"
                        : "animate-pulse bg-emerald-400"
                    }`}
                  />
                  {callType === "cold_call" ? "Cold Call" : "Warm Inbound"}
                </span>
                <span className="font-mono text-zinc-300">
                  {isRinging ? "Ringing..." : formatDuration(elapsedSec)}
                </span>
              </div>

              {/* Caller Avatar + Reactive 3D Acoustic Orb */}
              <div className="relative mt-6 flex h-44 w-44 items-center justify-center">
                <Hero3DOrb
                  size={176}
                  active={isAiSpeaking || isRecording || coworkListening || isRinging}
                  intensity={isRecording ? micLevel : isAiSpeaking ? 0.72 : 0.35}
                  tone={
                    coworkListening
                      ? "cyan"
                      : isRecording
                      ? "rose"
                      : isRinging
                      ? "amber"
                      : "sky"
                  }
                  className="absolute inset-0"
                />
                <VoiceAuraOrb
                  initials={getInitials(leadCard?.full_name)}
                  isAiSpeaking={isAiSpeaking}
                  isRecording={isRecording}
                  coworkListening={coworkListening}
                  isRinging={isRinging}
                  micLevel={micLevel}
                  size="lg"
                />
              </div>

              {/* Caller Name & Status */}
              <h2 className="mt-5 text-center text-xl font-bold tracking-tight text-white">
                {leadCard?.full_name || "Connecting..."}
              </h2>
              <p className="mt-1 text-center text-xs font-medium text-zinc-400">
                {isRinging
                  ? `Ringing ${firstName}...`
                  : callEnded
                  ? `Call Ended · ${callOutcome.replace(/_/g, " ")}`
                  : isAiSpeaking
                  ? `${firstName} is speaking...`
                  : isWebRTCActive && !nativeRequested
                  ? "Mic off"
                  : isWebRTCActive && (webrtcStatus === "error" || webrtcStatus === "closed")
                  ? "Audio disconnected"
                  : isWebRTCActive && (webrtcStatus === "connecting" || !webrtcStatus)
                  ? "Connecting audio…"
                  : isWebRTCActive && webrtcMuted
                  ? "Mic muted"
                  : processingTurn
                  ? "Thinking..."
                  : isRecording
                  ? "Listening to you..."
                  : deadAirPromptVisible
                  ? "Prospect waiting on the line..."
                  : isWebRTCActive
                  ? "Connected · Speak anytime"
                  : "On the line"}
              </p>
              <span
                className={`mt-2.5 rounded-full border px-2.5 py-0.5 text-[10px] font-medium capitalize ${getMoodStyle(
                  liveMood
                )}`}
              >
                {liveMood}
              </span>

              {/* Live Mic Level / Speaking Waveform Bars */}
              <div
                aria-label="Audio level waveform"
                className="mt-6 flex h-10 items-center justify-center gap-1"
              >
                {[0.35, 0.7, 1.0, 0.85, 0.55, 0.9, 0.6, 0.4, 0.75, 0.5, 0.3].map((weight, idx) => {
                  const activeMicHeight = Math.max(12, Math.min(100, Math.round(micLevel * 140 * weight)));
                  return (
                    <span
                      key={idx}
                      style={
                        isRecording
                          ? { height: `${activeMicHeight}%` }
                          : isAiSpeaking
                          ? { animationDelay: `${idx * 75}ms`, height: `${Math.round(30 + weight * 65)}%` }
                          : undefined
                      }
                      className={`w-1 rounded-full transition-[height] duration-75 ${
                        isRecording
                          ? "bg-emerald-400"
                          : isAiSpeaking
                          ? "animate-wave-bar bg-sky-300"
                          : isRinging
                          ? "animate-pulse h-2 bg-amber-400/70"
                          : "h-1.5 bg-white/[0.14]"
                      }`}
                    />
                  );
                })}
              </div>

              {/* Latest-Turn Caption */}
              <div className="surface-recessed mt-5 w-full rounded-2xl px-4 py-3 text-center">
                <span className="block text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  {liveDraft
                    ? "You (Speaking)"
                    : webrtcCustomerInterim
                    ? firstName
                    : turns.length > 0
                    ? turns[turns.length - 1].speaker === "customer"
                      ? firstName
                      : "You"
                    : "Caption"}
                </span>
                <p className="mt-1 line-clamp-3 text-xs leading-relaxed text-zinc-200">
                  {liveDraft
                    ? liveDraft
                    : webrtcCustomerInterim
                    ? webrtcCustomerInterim
                    : isRinging
                    ? `Dialing ${firstName}... waiting for pickup.`
                    : turns.length > 0
                    ? turns[turns.length - 1].transcript
                    : "Connected — say hello to start your pitch."}
                </p>
              </div>

              {deadAirPromptVisible && !callEnded && !isRinging && (
                <p className="mt-3 rounded-full border border-amber-500/35 bg-amber-500/12 px-3 py-1 text-[11px] font-medium text-amber-200">
                  Prospect waiting on the line...
                </p>
              )}

              {/* Dialer Action Buttons */}
              <div className="mt-6 grid w-full grid-cols-3 gap-3 text-[11px]">
                {/* Line Audio Ambience Toggle */}
                <button
                  type="button"
                  aria-pressed={lineAudioEnabled}
                  disabled={callEnded}
                  onClick={toggleLineAudio}
                  className={`flex flex-col items-center gap-1.5 rounded-2xl border py-3 font-medium transition disabled:opacity-40 ${
                    lineAudioEnabled
                      ? "border-emerald-500/45 bg-emerald-500/15 text-emerald-200"
                      : "border-sky-200/[0.18] bg-white/[0.04] text-zinc-300 hover:bg-white/[0.08]"
                  }`}
                >
                  <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M11 5L6 9H2v6h4l5 4V5z" />
                    <path d="M15.54 8.46a5 5 0 010 7.07" />
                    <path d="M19.07 4.93a10 10 0 010 14.14" />
                  </svg>
                  <span>{lineAudioEnabled ? "Line: ON" : "Line: OFF"}</span>
                </button>

                {/* Speak / Stop / Interrupt / WebRTC Mute */}
                <button
                  type="button"
                  disabled={
                    isWebRTCActive
                      ? nativeUnavailable
                      : callEnded || loadingSession || isRinging || coworkListening || (!autoListenActive && processingTurn && !canInterruptNow)
                  }
                  onClick={
                    isWebRTCActive
                      ? toggleNativeMic
                      : micMode === "auto"
                      ? toggleAuto
                      : () => (isRecording ? stopMicCapture() : void startMicCapture())
                  }
                  className={`flex flex-col items-center gap-1.5 rounded-2xl border py-3 font-semibold transition disabled:opacity-40 ${
                    isWebRTCActive
                      ? webrtcMuted
                        ? "border-amber-400/70 bg-amber-500/20 text-amber-100 hover:bg-amber-500/30"
                        : "border-emerald-400/65 bg-emerald-500 text-zinc-950 hover:bg-emerald-400"
                      : isRecording
                      ? "border-rose-400/70 bg-rose-500 text-white shadow-[0_0_24px_rgba(244,63,94,0.4)]"
                      : canInterruptNow
                      ? "border-amber-400/70 bg-amber-500 text-zinc-950"
                      : "border-sky-200/60 bg-sky-500 text-white hover:bg-sky-400"
                  }`}
                >
                  <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M12 1a3 3 0 00-3 3v8a3 3 0 006 0V4a3 3 0 00-3-3z" />
                    <path d="M19 10v2a7 7 0 01-14 0v-2M12 19v4M8 23h8" />
                    {isWebRTCActive && webrtcMuted && <line x1="2" y1="2" x2="22" y2="22" />}
                  </svg>
                  <span>
                    {isWebRTCActive
                      ? nativeAction
                      : micMode === "auto"
                      ? autoListenActive
                        ? "Stop Auto"
                        : "Start Auto"
                      : isRecording
                      ? "Send"
                      : canInterruptNow
                      ? "Interrupt"
                      : "Speak"}
                  </span>
                </button>

                {/* Wake Cowork Voice Button */}
                <button
                  type="button"
                  disabled={callEnded || loadingSession || coworkSending}
                  onClick={() => void toggleHeyCowork()}
                  className={`flex flex-col items-center gap-1.5 rounded-2xl border py-3 font-semibold transition disabled:opacity-40 ${
                    coworkListening
                      ? "animate-pulse border-cyan-400/80 bg-cyan-500 text-zinc-950 shadow-[0_0_24px_rgba(6,182,212,0.45)]"
                      : "border-cyan-500/35 bg-cyan-500/10 text-cyan-200 hover:bg-cyan-500/20"
                  }`}
                >
                  <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M12 2l2.4 7.4H22l-6.2 4.5 2.4 7.4L12 16.8l-6.2 4.5 2.4-7.4L2 9.4h7.6z" />
                  </svg>
                  <span>{coworkListening ? "Send Doc" : coworkSending ? "Sharing..." : "Hey Cowork"}</span>
                </button>
              </div>

              {/* End Call Button */}
              <button
                type="button"
                disabled={endingCall || loadingSession}
                onClick={handleEndAndDebrief}
                className="mt-5 flex h-14 w-14 items-center justify-center rounded-full bg-rose-500 text-white shadow-[0_10px_30px_-6px_rgba(244,63,94,0.7)] transition hover:bg-rose-400 active:scale-95 disabled:opacity-50"
                aria-label={endingCall ? "Analyzing call" : callEnded ? "Open debrief" : "End call"}
                title={callEnded ? "Open Debrief" : "End Call"}
              >
                <svg className="h-6 w-6" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M10.68 13.31a16 16 0 003.41 2.6l1.27-1.27a2 2 0 012.11-.45 12.84 12.84 0 002.81.7 2 2 0 011.72 2v3a2 2 0 01-2.18 2 19.79 19.79 0 01-8.63-3.07 19.42 19.42 0 01-3.33-2.67m-2.67-3.34a19.79 19.79 0 01-3.07-8.63A2 2 0 014.11 2h3a2 2 0 012 1.72 12.84 12.84 0 00.7 2.81 2 2 0 01-.45 2.11L8.09 9.91" />
                  <line x1="22" y1="2" x2="2" y2="22" />
                </svg>
              </button>
              <span className="mt-2 text-[11px] font-medium text-zinc-400">
                {endingCall ? "Analyzing..." : callEnded ? "Open Debrief" : "End Call"}
              </span>
            </div>
          </section>
        ) : (
        <section className="call-stage flex min-w-0 flex-1 flex-col">
          {/* Prospect Live Presence Strip */}
          <div className="buyer-presence surface-recessed flex shrink-0 flex-wrap items-center justify-between gap-3 border-x-0 border-t-0 border-b border-sky-200/15 bg-[#081224]/75 px-4 py-3 sm:px-5">
            <div className="flex min-w-0 items-center gap-3.5">
              <VoiceAuraOrb
                initials={getInitials(leadCard?.full_name)}
                isAiSpeaking={isAiSpeaking}
                isRecording={isRecording}
                coworkListening={coworkListening}
                isRinging={isRinging}
                micLevel={micLevel}
                size="sm"
              />

              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-white">{firstName}</span>
                  {isAiSpeaking ? (
                    <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-sky-200">
                      <span className="flex h-3 items-center gap-0.5">
                        {[0, 120, 240, 80, 180].map((delay, i) => (
                          <span
                            key={i}
                            style={{ animationDelay: `${delay}ms` }}
                            className="animate-wave-bar h-3 w-0.5 rounded-full bg-sky-300"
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
                    <span className="text-[11px] text-zinc-400">{isWebRTCActive ? lineState : "On the line"}</span>
                  )}
                </div>
                <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-zinc-400">
                  {pinnedVoice && <span className="truncate">{isWebRTCActive ? pinnedVoice.voice_id + (providerModeInfo?.id === "gemini_duplex_webrtc" ? " · Duplex" : " · Live") : pinnedVoice.voice_label}</span>}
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

            <div className="pointer-events-none hidden xl:flex">
              <div className="flex items-center gap-2 rounded-full border border-emerald-500/30 bg-[#0b231d]/95 px-3 py-1.5 text-[11px] font-medium text-emerald-100 shadow-lg backdrop-blur">
                <span
                  className={`h-2 w-2 rounded-full ${
                    callEnded
                      ? "bg-zinc-400"
                      : isRinging
                      ? "animate-ping bg-amber-300"
                      : coworkListening || coworkSending
                      ? "animate-pulse bg-cyan-300"
                      : isRecording
                      ? "animate-pulse bg-rose-400"
                      : processingTurn || speculatingDraft
                      ? "animate-pulse bg-emerald-300"
                      : isAiSpeaking
                      ? "animate-pulse bg-sky-200"
                      : "bg-emerald-400"
                  }`}
                />
                <span>
                  {callEnded
                    ? `Call ended · ${callOutcome.replace(/_/g, " ")}`
                    : isRinging
                    ? `Ringing ${leadCard?.full_name?.split(" ")[0] || "prospect"}...`
                    : coworkListening
                    ? "Cowork listening..."
                    : coworkSending
                    ? "Cowork sharing doc..."
                    : isRecording
                    ? "Listening to you..."
                    : speculatingDraft
                    ? "Preparing reply..."
                    : processingTurn
                    ? "Buyer thinking..."
                    : isAiSpeaking
                    ? "Buyer speaking..."
                    : isWebRTCActive ? lineState : "Line open · Ready"}
                </span>
              </div>
            </div>
            <div className="audio-tools flex items-center gap-2">
              {reviewActive && <button className="rounded-lg border border-teal-200/30 px-2 py-1 text-[11px] text-teal-200"
                title="Discard voice samples and turn off Gemini review" disabled={endingCall}
                onClick={() => { reviewEnabled.current = false; webrtcClientRef.current?.stopReview(); samples.current = []; setReviewActive(false); }}>
                Voice review · Cancel
              </button>}
              <button
                type="button"
                aria-pressed={lineAudioEnabled}
                disabled={callEnded}
                onClick={toggleLineAudio}
                title="Toggle subtle 300-3400 Hz phone-line comfort noise"
                className={`rounded-xl border px-2.5 py-1.5 text-[11px] font-medium transition disabled:opacity-40 ${
                  lineAudioEnabled
                    ? "border-emerald-500/45 bg-emerald-500/15 text-emerald-200"
                    : "border-sky-200/[0.22] bg-white/[0.04] text-zinc-400 hover:bg-white/[0.08] hover:text-zinc-200"
                }`}
              >
                Line Audio: {lineAudioEnabled ? "ON" : "OFF"}
              </button>
              {!silentDevVoice && pinnedVoice?.provider === "sarvam" && (
                <div
                  className="inline-flex rounded-xl border border-sky-200/[0.22] bg-white/[0.04] p-0.5 text-[11px]"
                  role="group"
                  aria-label="Voice speed or quality"
                >
                  {(
                    [
                      { id: "quality", label: "Expressive" },
                      { id: "fast", label: "Fast" },
                    ] as const
                  ).map((m) => {
                    const active = ttsMode === m.id;
                    return (
                      <button
                        key={m.id}
                        type="button"
                        aria-pressed={active}
                        onClick={() => {
                          setTtsMode(m.id);
                          try {
                            localStorage.setItem("pitchcraft_tts_mode", m.id);
                          } catch {
                            // ignore storage errors
                          }
                        }}
                        className={`rounded-lg px-2.5 py-1 font-medium transition ${
                          active
                            ? "bg-emerald-500/20 text-emerald-200"
                            : "text-zinc-400 hover:text-zinc-200"
                        }`}
                      >
                        {m.label}
                      </button>
                    );
                  })}
                </div>
              )}
              {!isWebRTCActive && isAiSpeaking && (
                <button
                  type="button"
                  onClick={stopVoicePlayback}
                  className="rounded-xl border border-sky-200/[0.22] bg-white/[0.05] px-3 py-1.5 text-[11px] font-medium text-zinc-300 transition hover:bg-white/[0.1] hover:text-white"
                >
                  Mute / Stop Voice
                </button>
              )}
            </div>
          </div>

          {/* Cold-Call Ringing Banner */}
          {isRinging && (
            <div
              role="status"
              aria-live="polite"
              className="mx-4 mt-3 flex items-center justify-between gap-3 rounded-2xl border border-amber-500/40 bg-amber-500/12 px-4 py-2.5 text-xs text-amber-100 sm:mx-5"
            >
              <div className="flex items-center gap-2.5">
                <span className="h-2.5 w-2.5 animate-ping rounded-full bg-amber-400" />
                <span className="font-semibold">Ringing {firstName}...</span>
                <span className="hidden text-amber-200/80 sm:inline">
                  Cold call dialing · pickup greeting incoming
                </span>
              </div>
              <span className="font-mono text-[10px] uppercase tracking-wider text-amber-300">
                400+425 Hz
              </span>
            </div>
          )}

          {/* Dead-Air Silence Check-In Banner */}
          {deadAirPromptVisible && !callEnded && !isRinging && (
            <div
              role="status"
              className="mx-4 mt-3 flex items-center gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2 text-xs text-amber-200 sm:mx-5"
            >
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-amber-400" />
              <span>Prospect waiting on the line...</span>
            </div>
          )}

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
            <div className="mx-4 mt-3 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-sky-300/40 bg-sky-400/15 px-4 py-3 sm:mx-5">
              <div className="text-xs text-zinc-100">
                <strong className="capitalize text-sky-100">
                  Call Ended · {callOutcome.replace(/_/g, " ")}
                </strong>{" "}
                — Ready to reveal hidden budget, bluffs, and coaching feedback.
              </div>
              <button
                type="button"
                disabled={endingCall}
                onClick={handleEndAndDebrief}
                className="rounded-xl bg-sky-500 px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-sky-400 disabled:opacity-50"
              >
                {endingCall ? "Analyzing..." : "Open Debrief →"}
              </button>
            </div>
          )}

          {/* Transcript Feed */}
          <div className="transcript flex-1 space-y-4 overflow-y-auto px-4 py-5 sm:px-5">
            {loadingSession ? (
              <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
                <span className="h-6 w-6 animate-spin rounded-full border-2 border-sky-300/30 border-t-sky-300" />
                <p className="text-xs text-zinc-400">Connecting to prospect...</p>
              </div>
            ) : (
              turns.map((t) => {
                const isRep = t.speaker === "trainee";
                return (
                  <div
                    key={t.optimistic_id || t.streaming_id || `${t.turn_index}-${t.speaker}`}
                    className={`animate-message-in flex flex-col ${isRep ? "items-end" : "items-start"}`}
                  >
                    <div
                      className={`chat-bubble max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed sm:max-w-[78%] ${
                        isRep
                          ? t.optimistic_id
                            ? "rounded-br-md bg-gradient-to-br from-sky-500/85 to-blue-600/85 text-white/95 shadow-md shadow-sky-950/30"
                            : "rounded-br-md bg-gradient-to-br from-sky-500 to-blue-600 text-white shadow-[0_8px_20px_-8px_rgba(14,165,233,0.45)]"
                          : "surface-card rounded-bl-md text-slate-100"
                      }`}
                    >
                      <p className="whitespace-pre-wrap break-words">
                        {t.transcript}
                        {t.streaming_id && (
                          <span className="ml-1 inline-block h-3.5 w-0.5 animate-pulse bg-sky-300 align-middle" />
                        )}
                      </p>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2 px-1 text-[11px] text-zinc-400">
                      <span>
                        {isRep
                          ? t.optimistic_id
                            ? "You · Sending..."
                            : "You"
                          : t.streaming_id
                          ? `${firstName} · Streaming...`
                          : firstName}
                      </span>
                      {t.detected_price_offer != null && (
                        <span className="rounded-md border border-amber-500/25 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] text-amber-300">
                          Offer ₹{t.detected_price_offer.toLocaleString("en-IN")}
                        </span>
                      )}
                      {isRep && t.doc_verification_status && (
                        <span
                          className={`rounded-md border px-1.5 py-0.5 text-[10px] font-medium ${
                            t.doc_verification_status === "confirmed"
                              ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
                              : t.doc_verification_status === "mismatch"
                              ? "border-amber-500/40 bg-amber-500/15 text-amber-200"
                              : "border-sky-500/30 bg-sky-500/10 text-sky-200"
                          }`}
                        >
                          {t.doc_verification_status === "confirmed"
                            ? "Doc Verified ✓"
                            : t.doc_verification_status === "mismatch"
                            ? "Doc Mismatch ⚠"
                            : "Doc Referenced"}
                        </span>
                      )}
                      {!isRep && t.llm_provider && !t.is_fallback && (
                        <span className="rounded-md border border-sky-300/30 bg-sky-400/10 px-1.5 py-0.5 text-[10px] font-medium text-sky-100">
                          {t.llm_provider === "sarvam" ? "Sarvam 105B" : t.llm_provider}
                        </span>
                      )}
                      {!isRep && t.speculative_hit && (
                        <span
                          title="Response was pre-warmed during your micro-pause"
                          className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300"
                        >
                          Pre-warmed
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
                      {!isRep && (t.ttfa_ms || t.llm_latency_ms || t.tts_latency_ms) ? (
                        <span className="font-mono text-[10px] text-slate-400">
                          {t.ttfa_ms ? `TTFA ${t.ttfa_ms}ms · ` : ""}
                          {t.llm_latency_ms || 0}ms · TTS {t.tts_latency_ms || 0}ms
                        </span>
                      ) : null}
                    </div>
                  </div>
                );
              })
            )}

            {webrtcCustomerInterim &&
              (turns.length === 0 ||
                turns[turns.length - 1].speaker !== "customer" ||
                turns[turns.length - 1].transcript !== webrtcCustomerInterim) && (
                <div className="animate-message-in flex flex-col items-start">
                  <div className="surface-card max-w-[85%] rounded-2xl rounded-bl-md px-4 py-3 text-sm leading-relaxed text-slate-100 sm:max-w-[78%]">
                    <p className="whitespace-pre-wrap break-words">
                      {webrtcCustomerInterim}
                      <span className="ml-1 inline-block h-3.5 w-0.5 animate-pulse bg-sky-300 align-middle" />
                    </p>
                  </div>
                  <div className="mt-1.5 px-1 text-[11px] text-zinc-400">
                    <span>{firstName} · Live WebRTC...</span>
                  </div>
                </div>
              )}

            {liveDraft && (
              <div className="animate-message-in flex flex-col items-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-md border border-sky-300/35 bg-sky-400/10 px-4 py-2.5 text-sm italic text-sky-100 sm:max-w-[78%]">
                  <span className="whitespace-pre-wrap break-words">{liveDraft}</span>
                  <span className="ml-1 inline-block h-3.5 w-0.5 animate-pulse bg-sky-200 align-middle" />
                </div>
                {speculatingDraft && (
                  <span className="mt-1 px-1 text-[10px] text-emerald-300/90">
                    Pre-warming response...
                  </span>
                )}
              </div>
            )}

            {processingTurn && !streamingReplyActive && (
              <div className="animate-message-in flex items-start" aria-label="Prospect is responding">
                <div className="surface-card flex items-center gap-1.5 rounded-2xl rounded-bl-md px-4 py-3">
                  <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-300 [animation-delay:0ms]" />
                  <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-300 [animation-delay:150ms]" />
                  <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-300 [animation-delay:300ms]" />
                </div>
              </div>
            )}

            <div ref={transcriptEndRef} />
          </div>

          {/* Ergonomic Voice & Input Dock */}
          <div className="call-dock surface-elevated shrink-0 border-x-0 border-b-0 border-t border-sky-200/15 bg-[#081224]/92 px-4 py-3.5 sm:px-5 sm:py-4">
            <div className="mx-auto max-w-2xl space-y-2.5 sm:space-y-3">
              {coachWhisperEnabled && !isPracticeBranch && challengeTip && !callEnded && (
                <p className="text-center text-xs font-medium leading-snug text-teal-200">{challengeTip}</p>
              )}
              {coachWhisperEnabled && coachWhisper && !callEnded && (
                <div
                  role="status"
                  className="flex items-start gap-2 rounded-xl border border-sky-300/25 bg-sky-400/[0.08] px-3 py-2 text-[11px] text-sky-100"
                >
                  <span className="shrink-0 font-semibold uppercase tracking-wider text-sky-200">
                    Coach
                  </span>
                  <span className="leading-snug text-zinc-200">{coachWhisper}</span>
                </div>
              )}
              {/* Primary Voice Controls Row */}
              <div className="voice-controls flex items-center justify-center gap-2 sm:gap-3">
                {isWebRTCActive ? (
                  <>
                    <div className="hidden shrink-0 items-center gap-1.5 rounded-xl border border-sky-300/25 bg-[#071f3b]/70 px-3 py-2 text-[11px] font-medium text-sky-100 sm:flex">
                      <span
                        className={`h-2 w-2 rounded-full ${
                          webrtcStatus === "live"
                            ? "bg-emerald-400"
                            : webrtcStatus === "connecting"
                            ? "animate-pulse bg-sky-300"
                            : webrtcStatus === "muted"
                            ? "bg-amber-300"
                            : !nativeRequested ? "bg-slate-400" : "bg-rose-400"
                        }`}
                      />
                      <span>
                        {providerModeInfo?.id === "gemini_duplex_webrtc"
                          ? "Duplex 1 · Overlapping"
                          : "Live 1 · Barge-In"}
                      </span>
                    </div>

                    <button
                      type="button"
                      aria-pressed={webrtcMuted}
                      disabled={nativeUnavailable}
                      onClick={toggleNativeMic}
                      className={`relative flex flex-1 max-w-sm items-center justify-center gap-2 rounded-2xl px-4 py-3 text-xs font-semibold transition-all active:scale-[0.98] disabled:opacity-40 sm:gap-2.5 sm:px-6 sm:py-3.5 sm:text-sm ${
                        webrtcMuted
                          ? "border border-amber-400/60 bg-amber-500/20 text-amber-100 shadow-[0_0_24px_rgba(245,158,11,0.28)] hover:bg-amber-500/30"
                          : "bg-emerald-500 text-zinc-950 shadow-[0_8px_24px_-6px_rgba(16,185,129,0.55)] hover:bg-emerald-400"
                      }`}
                    >
                      <svg className="h-4.5 w-4.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <path d="M12 1a3 3 0 00-3 3v8a3 3 0 006 0V4a3 3 0 00-3-3z" />
                        <path d="M19 10v2a7 7 0 01-14 0v-2M12 19v4M8 23h8" />
                        {webrtcMuted && <line x1="2" y1="2" x2="22" y2="22" />}
                      </svg>
                      <span>{nativeAction}</span>
                    </button>
                  </>
                ) : (
                  <>
                {/* Mode Toggle Pill (visible on mobile + desktop: Hold | Tap | Auto) */}
                <div
                  role="group"
                  aria-label="Microphone capture mode"
                  className="flex shrink-0 rounded-xl border border-sky-200/[0.16] bg-[#071f3b]/65 p-1 text-[11px]"
                >
                  <button
                    type="button"
                    aria-pressed={micMode === "ptt"}
                    onClick={(e) => {
                      autoListenActiveRef.current = false;
                      setAutoListenActive(false);
                      if (isRecording) stopMicCapture(true);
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
                      autoListenActiveRef.current = false;
                      setAutoListenActive(false);
                      if (isRecording) stopMicCapture(true);
                      setMicMode("toggle");
                      e.currentTarget.blur();
                    }}
                    className={`rounded-lg px-2.5 py-1.5 font-medium transition ${
                      micMode === "toggle" ? "bg-white/[0.1] text-white" : "text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    Tap
                  </button>
                  <button
                    type="button"
                    aria-pressed={micMode === "auto"}
                    title="Hands-free auto-send on pause (recommended with headphones)"
                    onClick={(e) => {
                      if (isRecording) stopMicCapture(true);
                      setMicMode("auto");
                      e.currentTarget.blur();
                    }}
                    className={`rounded-lg px-2.5 py-1.5 font-medium transition ${
                      micMode === "auto" ? "bg-sky-500/25 text-sky-200" : "text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    Auto
                  </button>
                </div>

                {/* Main Tactile Mic Button */}
                {micMode === "ptt" ? (
                  <button
                    type="button"
                    disabled={callEnded || loadingSession || (processingTurn && !canInterruptNow)}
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
                        : canInterruptNow
                        ? "bg-amber-500 text-zinc-950 shadow-[0_8px_24px_-6px_rgba(245,158,11,0.55)] hover:bg-amber-400"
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
                    ) : canInterruptNow ? (
                      <>
                        <svg className="h-4.5 w-4.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <path d="M12 1a3 3 0 00-3 3v8a3 3 0 006 0V4a3 3 0 00-3-3z" />
                          <path d="M19 10v2a7 7 0 01-14 0v-2M12 19v4M8 23h8" />
                        </svg>
                        Hold to Interrupt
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
                ) : micMode === "toggle" ? (
                  <button
                    type="button"
                    disabled={callEnded || loadingSession || (processingTurn && !canInterruptNow)}
                    onClick={() => (isRecording ? stopMicCapture() : void startMicCapture())}
                    className={`relative flex flex-1 max-w-sm items-center justify-center gap-2 rounded-2xl px-4 py-3 text-xs font-semibold transition-all active:scale-[0.98] disabled:opacity-40 sm:gap-2.5 sm:px-6 sm:py-3.5 sm:text-sm ${
                      isRecording
                        ? "bg-rose-500 text-white shadow-[0_0_32px_rgba(244,63,94,0.45)] ring-4 ring-rose-500/25"
                        : canInterruptNow
                        ? "bg-amber-500 text-zinc-950 shadow-[0_8px_24px_-6px_rgba(245,158,11,0.55)] hover:bg-amber-400"
                        : "bg-sky-500 text-white shadow-[0_8px_24px_-6px_rgba(56,189,248,0.55)] hover:bg-sky-400"
                    }`}
                  >
                    {isRecording ? (
                      <>
                        <span className="h-2.5 w-2.5 rounded-sm bg-white" />
                        Tap to Stop &amp; Send
                      </>
                    ) : canInterruptNow ? (
                      <>
                        <svg className="h-4.5 w-4.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <path d="M12 1a3 3 0 00-3 3v8a3 3 0 006 0V4a3 3 0 00-3-3z" />
                          <path d="M19 10v2a7 7 0 01-14 0v-2M12 19v4M8 23h8" />
                        </svg>
                        Tap to Interrupt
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
                ) : (
                  <button
                    type="button"
                    disabled={endingCall || callEnded || loadingSession || coworkListening}
                    onClick={toggleAuto}
                    className={`relative flex flex-1 max-w-sm items-center justify-center gap-2 rounded-2xl px-4 py-3 text-xs font-semibold transition-all active:scale-[0.98] disabled:opacity-40 sm:gap-2.5 sm:px-6 sm:py-3.5 sm:text-sm ${
                      autoListenActive
                        ? "bg-sky-500 text-zinc-950 shadow-[0_0_28px_rgba(14,165,233,0.45)] ring-4 ring-sky-500/25"
                        : "bg-sky-600/90 text-white shadow-[0_8px_24px_-6px_rgba(2,132,199,0.55)] hover:bg-sky-500"
                    }`}
                  >
                    {autoListenActive ? (
                      <>
                        <span className="flex h-4 items-center gap-0.5">
                          {[0, 120, 220, 90].map((d, i) => (
                            <span
                              key={i}
                              style={{ animationDelay: `${d}ms` }}
                              className="animate-wave-bar h-4 w-0.5 rounded-full bg-[#082342]/70"
                            />
                          ))}
                        </span>
                        {sttCaptureMode === "server_audio" ? "Stop · " + duplexStatus : isRecording ? "Auto Live · Pause to Send" : "Auto Live · Waiting"}
                      </>
                    ) : (
                      <>
                        <svg className="h-4.5 w-4.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <path d="M12 1a3 3 0 00-3 3v8a3 3 0 006 0V4a3 3 0 00-3-3z" />
                          <path d="M19 10v2a7 7 0 01-14 0v-2M12 19v4M8 23h8" />
                        </svg>
                        Start Auto Voice
                        <span className="rounded bg-black/20 px-1.5 py-0.5 text-[10px] font-medium">
                          Headphones
                        </span>
                      </>
                    )}
                  </button>
                )}
                  </>
                )}

                <button
                  type="button"
                  disabled={callEnded || loadingSession || coworkSending}
                  onClick={() => void toggleHeyCowork()}
                  title="Wake Cowork by voice to share a document from the shared vault directly with this prospect"
                  className={`flex shrink-0 items-center justify-center gap-1.5 rounded-2xl border px-3.5 py-3 text-xs font-semibold transition active:scale-[0.98] disabled:opacity-40 sm:px-4 sm:py-3.5 ${
                    coworkListening
                      ? "animate-pulse border-cyan-300/80 bg-cyan-500 text-zinc-950 shadow-[0_0_24px_rgba(6,182,212,0.5)]"
                      : "border-cyan-500/40 bg-cyan-500/15 text-cyan-100 hover:bg-cyan-500/25"
                  }`}
                >
                  <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M12 2l2.4 7.4H22l-6.2 4.5 2.4 7.4L12 16.8l-6.2 4.5 2.4-7.4L2 9.4h7.6z" />
                  </svg>
                  <span className="hidden sm:inline">
                    {coworkListening ? "Send to Cowork" : coworkSending ? "Sharing..." : "Hey Cowork"}
                  </span>
                  <span className="sm:hidden">{coworkListening ? "Send" : "Cowork"}</span>
                </button>
              </div>

              {(coworkListening || coworkToast) && (
                <div className="animate-slide-up flex justify-center">
                  <span
                    className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-1 text-[11px] font-medium shadow-lg backdrop-blur-md ${
                      coworkListening
                        ? "border-cyan-400/50 bg-cyan-500/15 text-cyan-200"
                        : "border-emerald-400/45 bg-emerald-500/15 text-emerald-200"
                    }`}
                  >
                    {coworkListening ? (
                      <>
                        <span className="flex h-3 items-center gap-0.5" aria-hidden="true">
                          {[0, 120, 240].map((delay, i) => (
                            <span
                              key={i}
                              style={{ animationDelay: `${delay}ms` }}
                              className="animate-wave-bar h-3 w-0.5 rounded-full bg-cyan-300"
                            />
                          ))}
                        </span>
                        Listening for Cowork... Say &lsquo;Hey Cowork, share the pricing doc&rsquo; then click Send
                      </>
                    ) : (
                      `✓ ${coworkToast}`
                    )}
                  </span>
                </div>
              )}

              {!isWebRTCActive && <p className="cowork-tip hidden text-center text-[11px] text-slate-400 sm:block">
                Tip: Just say <span className="font-semibold text-cyan-300/90">&ldquo;Hey Cowork, share the pricing doc&rdquo;</span> anytime while speaking — no button needed.
              </p>}

              {customerCutInBanner && (
                <div className="flex justify-center">
                  <span className="rounded-full border border-orange-500/40 bg-orange-500/15 px-3 py-0.5 text-[11px] font-medium text-orange-200">
                    Customer cut in — keep answers sharper and ask a question!
                  </span>
                </div>
              )}

              {isRecording && interruptedBanner && (
                <div className="flex justify-center">
                  <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-3 py-0.5 text-[11px] font-medium text-amber-200">
                    Interrupted customer — speaking over them affects patience
                  </span>
                </div>
              )}

              {isRecording && sttCaptureMode === "server_audio" && (
                <div className="flex items-center justify-center gap-2.5 px-1 text-[11px] text-zinc-300">
                  <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-rose-500" />
                  <span className="shrink-0">Listening (Sarvam Saaras v4)</span>
                  <div className="h-1.5 w-28 overflow-hidden rounded-full bg-white/[0.1]">
                    <div
                      className="h-full rounded-full bg-emerald-400 transition-[width] duration-75"
                      style={{ width: `${Math.max(4, Math.round(micLevel * 100))}%` }}
                    />
                  </div>
                </div>
              )}

              {transcribingAudio && (
                <div className="flex items-center justify-center gap-2 text-[11px] text-sky-200">
                  <span className="h-3 w-3 animate-spin rounded-full border-2 border-sky-200/30 border-t-sky-200" />
                  Transcribing via Sarvam Saaras v4...
                </div>
              )}

              {isWebRTCActive ? (
                <p className="text-center text-[11px] text-sky-300/85">
                  {providerModeInfo?.id === "gemini_duplex_webrtc"
                    ? "Duplex 1 · Voice only, best in English. Tap Cowork for a private command."
                    : "Live 1 · Interrupt naturally. Tap Cowork to pause the buyer mic for a private command."}
                </p>
              ) : micMode === "auto" ? (
                <p className="text-center text-[11px] text-sky-300/80">
                  {sttCaptureMode === "server_audio"
                    ? "Full duplex · Mic stays on during replies. Speech uses server STT credits. Headphones recommended."
                    : "Browser speech · Wait for the buyer to finish. Choose server audio for full duplex."}
                </p>
              ) : null}

              {/* Quick Sales Moves Bar */}
              {allowText && !callEnded && (() => {
                const testDiscountPrice = Math.round((productInfo?.selling_price || 25000) * 0.6);
                const quickMoves = [
                  {
                    label: "Discovery",
                    prompt:
                      "Before we get into pricing, what is the biggest challenge or outcome you are hoping to solve right now?",
                  },
                  {
                    label: "Proof & refund",
                    prompt:
                      "We back this with verified onboarding SLAs and a written refund guarantee so there is zero risk on your side.",
                  },
                  {
                    label: "Offer 40% off",
                    prompt: `If I approve a special 40% discount today at ₹${testDiscountPrice.toLocaleString(
                      "en-IN"
                    )}, would you sign up right now?`,
                  },
                  {
                    label: "Disqualify",
                    prompt:
                      "Based on what you shared, our solution may not be the right fit right now — I would rather be honest than waste your budget.",
                  },
                ];
                return (
                  <div
                    role="group"
                    aria-label="Quick Sales Moves"
                    className="quick-moves flex items-center gap-1.5"
                  >
                    <span className="mr-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                      Quick Moves:
                    </span>
                    {quickMoves.map((move) => (
                      <button
                        key={move.label}
                        title={move.prompt}
                        type="button"
                        disabled={processingTurn || callEnded || loadingSession}
                        onClick={() => void handleQuickMove(move.prompt)}
                        className="rounded-lg border border-sky-200/[0.18] bg-white/[0.03] px-2.5 py-1 text-[11px] font-medium text-zinc-300 transition hover:border-sky-300/40 hover:bg-sky-400/15 hover:text-white disabled:cursor-not-allowed disabled:opacity-40"
                      >
                        {move.label}
                      </button>
                    ))}
                  </div>
                );
              })()}

              {/* Sleek Text Input Bar */}
              {allowText && <form onSubmit={handleTextSubmit} className="relative flex items-center gap-2">
                <input
                  value={textInput}
                  disabled={processingTurn || callEnded || loadingSession}
                  onChange={(e) => setTextInput(e.target.value)}
                  aria-label="Type your reply"
                  placeholder="Type a reply…"
                  className="input-field w-full rounded-xl py-2.5 pl-4 pr-20 text-xs disabled:opacity-40"
                />
                <button
                  type="submit"
                  disabled={processingTurn || callEnded || loadingSession || !textInput.trim()}
                  className="absolute right-1.5 inline-flex items-center gap-1 rounded-lg bg-white/[0.1] px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-sky-500 disabled:opacity-30"
                >
                  Send
                </button>
              </form>}
            </div>
          </div>
        </section>
        )}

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
          } surface-elevated shrink-0 flex-col gap-3 overflow-y-auto border-y-0 border-r-0 border-l border-sky-200/15 bg-[#081224]/94 p-4 pb-6 lg:static lg:z-auto lg:flex lg:w-80`}
        >
          {/* Mobile Drawer Header */}
          <div className="flex items-center justify-between border-b border-sky-200/[0.15] pb-2.5 lg:hidden">
            <span className="text-xs font-semibold text-white">Call Info &amp; Audio</span>
            <button
              type="button"
              aria-label="Close lead info drawer"
              onClick={() => setShowSidebarMobile(false)}
              className="flex h-7 w-7 items-center justify-center rounded-lg border border-sky-200/[0.18] bg-white/[0.04] text-xs text-zinc-300 transition hover:bg-white/[0.1] hover:text-white"
            >
              ✕
            </button>
          </div>

          {/* CRM Lead Card */}
          <div className="surface-card rounded-2xl p-3.5">
            <div className="mb-2.5 flex flex-wrap items-center justify-between gap-1.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                CRM Lead ({leadCard?.level || "basic"})
              </span>
              <div className="flex flex-wrap items-center gap-1">
                {selfMemoryActive && (
                  <span
                    title="Persona has a grounded personal backstory and remembers facts disclosed during the call"
                    className="rounded-full border border-sky-300/30 bg-sky-400/10 px-2 py-0.5 text-[10px] font-medium text-sky-200"
                  >
                    Self-Memory Active
                  </span>
                )}
                <span className="rounded-full border border-sky-200/[0.16] bg-white/[0.03] px-2 py-0.5 text-[10px] text-zinc-400">
                  Budget Hidden
                </span>
              </div>
            </div>

            {leadCard ? (
              <dl className="space-y-2.5 text-xs">
                <div>
                  <dt className="text-[10px] uppercase tracking-wider text-slate-400">Prospect</dt>
                  <dd className="mt-0.5 font-semibold text-white">{leadCard.full_name}</dd>
                </div>
                {leadCard.profession && (
                  <div>
                    <dt className="text-[10px] uppercase tracking-wider text-slate-400">Profile</dt>
                    <dd className="mt-0.5 text-zinc-300">
                      {leadCard.age ? `${leadCard.age} yrs · ` : ""}
                      {leadCard.profession}
                      {leadCard.city ? ` (${leadCard.city})` : ""}
                    </dd>
                  </div>
                )}
                <div>
                  <dt className="text-[10px] uppercase tracking-wider text-slate-400">Lead Source</dt>
                  <dd className="mt-0.5 text-zinc-300">{leadCard.lead_source}</dd>
                </div>
                {leadCard.known_requirement && (
                  <div>
                    <dt className="text-[10px] uppercase tracking-wider text-slate-400">Known Inquiry</dt>
                    <dd className="mt-0.5 leading-relaxed text-zinc-300">{leadCard.known_requirement}</dd>
                  </div>
                )}
              </dl>
            ) : (
              <p className="text-xs text-slate-400">Loading lead card...</p>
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
                      className="rounded-xl border border-sky-200/[0.15] bg-[#082242]/60 p-2.5 text-[11px]"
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
            <div className="surface-card rounded-2xl p-3.5 text-xs">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">Pitching</div>
              <div className="mt-1 break-words font-semibold text-white">{productInfo.name}</div>
              <div className="mt-1.5 inline-block rounded-lg border border-emerald-500/20 bg-emerald-500/10 px-2.5 py-1 font-mono text-xs font-semibold text-emerald-300">
                ₹{productInfo.selling_price.toLocaleString("en-IN")}
              </div>
              <p className="mt-2 break-words leading-relaxed text-zinc-400">{productInfo.short_description}</p>
            </div>
          )}

          {/* In-Call Document Sharing (RAG + Vocal Claim Verification) */}
          <div className="space-y-2.5 surface-card rounded-2xl border-sky-300/25 p-3.5 text-xs">
            <div className="flex items-center justify-between gap-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-sky-200">
                Share Doc (RAG)
              </div>
              <label
                className={`rounded-lg border border-sky-200/40 bg-sky-400/20 px-2.5 py-1 text-[10px] font-semibold text-violet-100 transition ${
                  uploadingDoc || callEnded ? "opacity-50" : "cursor-pointer hover:bg-sky-400/30"
                }`}
              >
                {uploadingDoc ? "Indexing..." : "Share File"}
                <input
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.md"
                  disabled={uploadingDoc || callEnded}
                  onChange={handleShareDocument}
                  className="sr-only"
                />
              </label>
            </div>
            <p className="text-[10px] leading-relaxed text-zinc-400">
              Send a brochure, pricing sheet, or SLA PDF mid-call. Speak facts aloud and the AI buyer cross-checks &amp; confirms them.
            </p>
            {lastDocStatus && (
              <div
                className={`space-y-1.5 rounded-lg border px-2.5 py-2 text-[10px] ${
                  lastDocStatus === "confirmed"
                    ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
                    : lastDocStatus === "mismatch"
                    ? "border-amber-500/40 bg-amber-500/15 text-amber-200"
                    : "border-sky-500/30 bg-sky-500/10 text-sky-200"
                }`}
              >
                <div className="font-semibold">
                  {lastDocStatus === "confirmed"
                    ? "Doc Verified ✓ — Spoken claim matches doc"
                    : lastDocStatus === "mismatch"
                    ? "Doc Mismatch ⚠ — Contradicts shared doc"
                    : "Doc Active — Buyer can reference shared info"}
                </div>
                {lastDocDetail?.summary && (
                  <p className="text-[10px] font-normal leading-snug text-zinc-200/90">
                    {lastDocDetail.summary}
                  </p>
                )}
                {lastDocDetail?.citations && lastDocDetail.citations.length > 0 && (
                  <ul className="space-y-1 border-t border-sky-200/[0.18] pt-1.5">
                    {lastDocDetail.citations.map((cit, idx) => (
                      <li key={`${cit.filename}-${cit.chunk_idx}-${idx}`} className="rounded bg-black/25 px-2 py-1 text-[10px]">
                        <div className="flex flex-wrap items-center justify-between gap-1 font-mono">
                          <span className="font-semibold text-zinc-100">{cit.metric.replace(/_/g, " ")}</span>
                          <span className="text-zinc-400">
                            {cit.filename} #{cit.chunk_idx}
                          </span>
                        </div>
                        <div className="mt-0.5 text-zinc-200">
                          Spoken: <strong>{cit.spoken_value}</strong> vs Doc: <strong>{cit.doc_value}</strong>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
            {docUploadNote && <p className="text-[10px] text-emerald-300">{docUploadNote}</p>}
            {sharedDocs.length > 0 && (
              <ul className="space-y-1.5">
                {sharedDocs.slice(0, 4).map((d) => (
                  <li
                    key={d.id}
                    className="flex items-center justify-between gap-2 surface-recessed rounded-lg px-2.5 py-1.5 text-[10px]"
                  >
                    <span className="truncate text-zinc-200">{d.filename}</span>
                    <span className="shrink-0 text-slate-400">{d.chunk_count}c</span>
                  </li>
                ))}
              </ul>
            )}
            <div className="flex items-center justify-between gap-2 rounded-lg border border-emerald-500/20 bg-emerald-500/[0.06] px-2.5 py-1.5 text-[10px] text-emerald-200">
              <span className="font-semibold">Sarvam Prism System-1</span>
              <span className="text-emerald-300/90">Guard Active</span>
            </div>
          </div>

          {/* Private In-Call Cowork Copilot */}
          <div className="space-y-2.5 surface-card rounded-2xl border-cyan-400/25 p-3.5 text-xs">
            <div className="flex items-center justify-between gap-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-cyan-300">
                Cowork Copilot
              </div>
              <span className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-[9px] font-semibold text-cyan-200">
                Private
              </span>
            </div>

            <p className="text-[11px] text-zinc-300">Only shared files reach the simulated buyer. Messages and invites stay as drafts. Times use IST.</p>
            <div className="flex flex-wrap gap-1">
              {(
                [
                  {
                    label: "Email pricing & SLA",
                    instruction: `Email ${firstName} the pricing breakdown and SLA terms discussed on this call.`,
                    channel: "email" as const,
                  },
                  {
                    label: "WhatsApp recap",
                    instruction: `Send ${firstName} a concise WhatsApp recap of our call and next steps.`,
                    channel: "whatsapp" as const,
                  },
                  {
                    label: "Plan 15m demo",
                    instruction: "Schedule a 15-minute demo tomorrow at ",
                    channel: "calendar" as const,
                  },
                ] as const
              ).map((chip) => (
                <button
                  key={chip.label}
                  type="button"
                  disabled={coworkSending}
                  onClick={() => chip.channel === "calendar" ? setCoworkInstruction(chip.instruction) : void handleRunCoworkAction(chip.instruction, chip.channel)}
                  className="rounded-lg border border-sky-200/[0.22] bg-white/[0.04] px-2 py-1 text-[10px] font-medium text-zinc-200 transition hover:border-cyan-500/40 hover:bg-cyan-500/15 hover:text-white disabled:opacity-40"
                >
                  {chip.label}
                </button>
              ))}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleRunCoworkAction();
              }}
              className="space-y-1.5"
            >
              <input
                type="text"
                value={coworkInstruction}
                onChange={(e) => setCoworkInstruction(e.target.value)}
                disabled={coworkSending}
                placeholder={`Share pricing, draft email or schedule at 6 pm IST...`}
                className="input-field w-full rounded-lg px-2.5 py-1.5 text-xs disabled:opacity-40"
              />
              <div className="flex gap-1.5">
                <input
                  type="email"
                  value={coworkRecipientEmail}
                  onChange={(e) => setCoworkRecipientEmail(e.target.value)}
                  disabled={coworkSending}
                  placeholder="Recipient email (optional)"
                  className="input-field min-w-0 flex-1 rounded-lg px-2.5 py-1.5 text-[11px] disabled:opacity-40"
                />
                <button
                  type="submit"
                  disabled={coworkSending || !coworkInstruction.trim()}
                  className="shrink-0 rounded-lg border border-cyan-500/40 bg-cyan-500/20 px-2.5 py-1.5 text-[10px] font-semibold text-cyan-100 transition hover:bg-cyan-500/30 disabled:opacity-40"
                >
                  {coworkSending ? "Working..." : "Run Cowork"}
                </button>
              </div>
            </form>

            {coworkError && (
              <p role="alert" className="text-[10px] text-rose-300">
                {coworkError}
              </p>
            )}

            {vaultDocs.length > 0 && (
              <div className="space-y-1.5 border-t border-sky-200/[0.15] pt-2">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
                  Shared Vault ({vaultDocs.length} docs) — Click or Say &ldquo;Hey Cowork&rdquo;
                </div>
                <div className="flex flex-wrap gap-1">
                  {vaultDocs.map((doc) => (
                    <button
                      key={doc.filename}
                      type="button"
                      disabled={coworkSending}
                      onClick={() =>
                        void submitCoworkVoiceResult({
                          filename: doc.filename,
                          transcript: `Share ${doc.title} with ${firstName}`,
                        })
                      }
                      title={doc.preview}
                      className="max-w-full truncate rounded-md border border-sky-200/[0.18] bg-[#071f3b]/65 px-2 py-1 text-[10px] text-zinc-300 transition hover:border-cyan-500/45 hover:bg-cyan-500/10 hover:text-cyan-100 disabled:opacity-40"
                    >
                      {doc.title.split("—")[0].trim()}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <CoworkActionList
              actions={coworkActions}
              prospectFirstName={firstName}
              copiedActionId={copiedCoworkActionId}
              onCopyAction={(id, text) => {
                void navigator.clipboard.writeText(text);
                setCopiedCoworkActionId(id);
                setTimeout(() => setCopiedCoworkActionId(null), 1500);
              }}
              compact
            />
          </div>

          {/* Audio Controls */}
          <div className="space-y-3 surface-card rounded-2xl p-3.5 text-xs">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">Audio Settings</div>

            <div>
              <label htmlFor="stt-source" className="mb-1.5 block text-[11px] text-zinc-400">
                Speech Recognition
              </label>
              <select
                id="stt-source"
                value={sttCaptureMode}
                disabled={autoListenActive || isRecording || coworkListening}
                onChange={(e) => setSttCaptureMode(e.target.value as "browser_free" | "server_audio")}
                className="input-field w-full rounded-xl px-3 py-2 text-xs"
              >
                <option value="server_audio">Sarvam Saaras v4 STT (Recommended · 12 modes)</option>
                <option value="browser_free">Browser Speech STT (Chrome only · Free)</option>
              </select>
            </div>

            <label
              className={`flex items-center justify-between gap-2 rounded-xl border border-sky-200/[0.15] bg-white/[0.02] px-3 py-2.5 ${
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
                className="h-4 w-4 accent-sky-400"
              />
            </label>

            <label className="flex cursor-pointer items-center justify-between gap-2 rounded-xl border border-sky-200/[0.15] bg-white/[0.02] px-3 py-2.5">
              <div>
                <span className="block text-[11px] text-zinc-300">Allow Customer Interrupts</span>
                <span className="block text-[10px] text-slate-400">Cuts in if you ramble (scales with mood)</span>
              </div>
              <input
                type="checkbox"
                checked={allowCustomerInterrupts}
                onChange={(e) => setAllowCustomerInterrupts(e.target.checked)}
                className="h-4 w-4 accent-sky-400"
              />
            </label>
          </div>
        </aside>
      </div>

      <DealCalculatorDrawer
        open={showCalcDrawer}
        onClose={() => setShowCalcDrawer(false)}
        defaultPrice={productInfo?.selling_price || 25000}
      />
    </div>
  );
}
