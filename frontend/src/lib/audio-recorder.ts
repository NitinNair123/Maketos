/**
 * Push-to-Talk (Default) & Headphones Hands-Free Voice Capture + Audio Player.
 * Supports:
 * 1. Server STT upload (Sarvam Saarika / Groq Whisper) via MediaRecorder WebM blobs
 * 2. Zero-credit Browser SpeechRecognition (en-IN) fallback
 * 3. Base64 WAV/MP3 playback from pinned Sarvam Bulbul or ElevenLabs Flash v2.5 voices,
 *    with automatic fallback to window.speechSynthesis (en-IN / hi-IN) when in 0-credit mode.
 */

export class AudioPlayerQueue {
  private currentAudio: HTMLAudioElement | null = null;
  private currentUtterance: SpeechSynthesisUtterance | null = null;
  private pendingResolve: (() => void) | null = null;
  private safetyTimer: number | null = null;
  private playbackGeneration = 0;

  private clearPending(): void {
    if (this.safetyTimer !== null && typeof window !== "undefined") {
      window.clearTimeout(this.safetyTimer);
      this.safetyTimer = null;
    }
    const resolve = this.pendingResolve;
    this.pendingResolve = null;
    if (resolve) resolve();
  }

  stop(): void {
    this.playbackGeneration += 1;
    if (this.currentAudio) {
      this.currentAudio.onended = null;
      this.currentAudio.onerror = null;
      this.currentAudio.pause();
      this.currentAudio.currentTime = 0;
      this.currentAudio = null;
    }
    if (this.currentUtterance) {
      this.currentUtterance.onend = null;
      this.currentUtterance.onerror = null;
      this.currentUtterance = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // Ignore browser speechSynthesis cancel errors
      }
    }
    this.clearPending();
  }

  isPlaying(): boolean {
    if (this.currentAudio && !this.currentAudio.paused) return true;
    if (
      typeof window !== "undefined" &&
      "speechSynthesis" in window &&
      (window.speechSynthesis.speaking || window.speechSynthesis.pending)
    ) {
      return true;
    }
    return this.pendingResolve !== null;
  }

  async playCustomerVoice(opts: {
    text: string;
    audioBase64?: string | null;
    mimeType?: string;
    useBrowserFallback?: boolean;
    languageCode?: string;
  }): Promise<void> {
    this.stop();
    const myGen = ++this.playbackGeneration;

    if (opts.audioBase64 && !opts.useBrowserFallback) {
      const mime = opts.mimeType || "audio/mpeg";
      const audio = new Audio(`data:${mime};base64,${opts.audioBase64}`);
      this.currentAudio = audio;
      await new Promise<void>((resolve) => {
        const done = () => {
          if (this.playbackGeneration === myGen) {
            this.currentAudio = null;
            this.pendingResolve = null;
          }
          resolve();
        };
        this.pendingResolve = done;
        audio.onended = done;
        audio.onerror = done;
        audio.play().catch(done);
      });
      return;
    }

    if (typeof window !== "undefined" && "speechSynthesis" in window && opts.text.trim()) {
      await new Promise<void>((resolve) => {
        let settled = false;
        const done = () => {
          if (settled) return;
          settled = true;
          if (this.safetyTimer !== null) {
            window.clearTimeout(this.safetyTimer);
            this.safetyTimer = null;
          }
          if (this.playbackGeneration === myGen) {
            this.currentUtterance = null;
            this.pendingResolve = null;
          }
          resolve();
        };

        this.pendingResolve = done;
        const utter = new SpeechSynthesisUtterance(opts.text);
        utter.lang = opts.languageCode || "en-IN";
        utter.rate = 1.03;

        const voices = window.speechSynthesis.getVoices();
        const indianVoice =
          voices.find((v) => v.lang.toLowerCase().includes("in")) ||
          voices.find((v) => v.lang.toLowerCase().startsWith("en"));
        if (indianVoice) utter.voice = indianVoice;

        // Retain reference so Chromium does not GC the utterance before onend fires
        this.currentUtterance = utter;
        utter.onend = done;
        utter.onerror = done;

        // Guard against Chromium speechSynthesis occasionally stalling without firing onend
        const maxDurationMs = Math.min(45000, Math.max(8000, opts.text.length * 140));
        this.safetyTimer = window.setTimeout(done, maxDurationMs);

        try {
          window.speechSynthesis.speak(utter);
        } catch {
          done();
        }
      });
    }
  }
}

export interface BrowserSpeechHandle {
  stop: () => void;
}

export function startBrowserSpeechCapture(
  _lang: string,
  onInterim: (txt: string) => void,
  onFinal: (txt: string) => void,
  onError: (msg: string) => void
): BrowserSpeechHandle | null {
  if (typeof window === "undefined") return null;
  const SpeechRec =
    (window as unknown as { SpeechRecognition?: new () => SpeechRecognitionInstance }).SpeechRecognition ||
    (window as unknown as { webkitSpeechRecognition?: new () => SpeechRecognitionInstance }).webkitSpeechRecognition;

  if (!SpeechRec) {
    onError("Browser Speech Recognition not supported in this browser; use Server Mic Audio or type.");
    return null;
  }

  const rec = new SpeechRec();
  // Use en-IN for both English & Romanized Hinglish so Latin-script transcripts stay clean
  rec.lang = "en-IN";
  rec.interimResults = true;
  rec.continuous = true;

  let latestTranscript = "";
  let finished = false;
  let hadFatalError = false;
  let fallbackTimer: number | null = null;

  const finalize = () => {
    if (finished) return;
    finished = true;
    if (fallbackTimer !== null) {
      window.clearTimeout(fallbackTimer);
      fallbackTimer = null;
    }
    const text = latestTranscript.trim();
    // Do not overwrite a real mic/permission error with an empty-transcript warning
    if (hadFatalError && !text) return;
    onFinal(text);
  };

  rec.onresult = (event: SpeechRecognitionEventLike) => {
    const finalizedParts: string[] = [];
    const interimParts: string[] = [];
    for (let i = 0; i < event.results.length; i++) {
      const piece = event.results[i][0]?.transcript?.trim();
      if (!piece) continue;
      if (event.results[i].isFinal) {
        finalizedParts.push(piece);
      } else {
        interimParts.push(piece);
      }
    }
    latestTranscript = [...finalizedParts, ...interimParts].join(" ").trim();
    onInterim(latestTranscript);
  };

  rec.onerror = (ev: { error?: string }) => {
    if (ev.error && ev.error !== "aborted" && ev.error !== "no-speech") {
      hadFatalError = true;
      const friendly =
        ev.error === "not-allowed" || ev.error === "service-not-allowed"
          ? "Microphone permission denied. Allow mic access in browser settings or type your reply."
          : ev.error === "audio-capture"
          ? "No microphone detected. Check your audio input device or type your reply."
          : ev.error === "network"
          ? "Browser speech recognition network error. Switch to Server STT or type your reply."
          : `Mic error: ${ev.error}`;
      onError(friendly);
    }
    if (
      ev.error === "not-allowed" ||
      ev.error === "service-not-allowed" ||
      ev.error === "audio-capture" ||
      ev.error === "network"
    ) {
      finalize();
    }
  };

  rec.onend = () => {
    finalize();
  };

  try {
    rec.start();
  } catch (err) {
    onError(err instanceof Error ? err.message : "Could not start browser microphone.");
    return null;
  }

  return {
    stop: () => {
      try {
        rec.stop();
      } catch {
        // ignore
      }
      // Safety fallback in case browser speech recognition delays or skips onend
      if (fallbackTimer === null && !finished) {
        fallbackTimer = window.setTimeout(() => finalize(), 450);
      }
    },
  };
}

interface SpeechRecognitionResultItem {
  0: { transcript: string };
  isFinal: boolean;
}

interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultItem>;
}

interface SpeechRecognitionInstance {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: ((ev: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}
