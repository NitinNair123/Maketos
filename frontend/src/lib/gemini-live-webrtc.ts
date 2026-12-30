"use client";

import {
  GoogleGenAI,
  InteractionWebRTCConnection,
  InteractionWebRTCTransport,
} from "@google/genai";
import {
  LiveWebRTCBootstrapResponse,
  LiveWebRTCSyncResponse,
  bootstrapLiveWebRTC,
  executeLiveWebRTCToolCall,
  syncLiveWebRTCTurn,
} from "@/lib/api";

export type WebRTCConnectionStatus = "connecting" | "live" | "muted" | "error" | "closed";

export interface GeminiLiveWebRTCCallbacks {
  onStatus: (status: WebRTCConnectionStatus, detail?: string) => void;
  onAiSpeakingChange: (speaking: boolean) => void;
  onInterimTranscript: (speaker: "trainee" | "customer", text: string) => void;
  onFinalizedTurn: (synced: LiveWebRTCSyncResponse) => void;
  onInterrupted?: () => void;
  onQuotaOrError: (message: string, isQuota: boolean) => void;
}

export class GeminiLiveWebRTCClient {
  private readonly sessionId: string;
  private readonly callbacks: GeminiLiveWebRTCCallbacks;
  private readonly modeOverride?: "gemini_live_webrtc" | "gemini_duplex_webrtc";

  private closed = false;
  private muted = false;
  private isDuplex = false;
  private bootstrapInfo: LiveWebRTCBootstrapResponse | null = null;
  private mediaStream: MediaStream | null = null;
  private audioElement: HTMLAudioElement | null = null;
  private transport: InteractionWebRTCTransport | null = null;
  private connection: InteractionWebRTCConnection | null = null;
  private transcriptBuffers = new Map<string, { source: "user" | "model"; text: string; finalized: boolean }>();

  constructor(
    sessionId: string,
    callbacks: GeminiLiveWebRTCCallbacks,
    modeOverride?: "gemini_live_webrtc" | "gemini_duplex_webrtc"
  ) {
    this.sessionId = sessionId;
    this.callbacks = callbacks;
    this.modeOverride = modeOverride;
  }

  async start(): Promise<void> {
    if (this.closed) return;
    this.callbacks.onStatus("connecting", "Minting ephemeral WebRTC session…");

    try {
      const boot = await bootstrapLiveWebRTC(this.sessionId, this.modeOverride);
      if (this.closed) return;
      this.bootstrapInfo = boot;
      this.isDuplex = Boolean(boot.is_duplex);

      this.mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
      });
      if (this.closed) {
        this.stopLocalMedia();
        return;
      }

      const audioEl = document.createElement("audio");
      audioEl.autoplay = true;
      audioEl.setAttribute("playsinline", "true");
      audioEl.style.display = "none";
      document.body.appendChild(audioEl);
      this.audioElement = audioEl;

      await this.connectToInteraction(boot.interaction_id, boot.auth_token);
    } catch (err) {
      if (this.closed) return;
      const msg = err instanceof Error ? err.message : "Could not connect Gemini Live WebRTC.";
      const isQuota = /429|quota|rate.?limit|exceeded/i.test(msg);
      this.callbacks.onStatus("error", msg);
      this.callbacks.onQuotaOrError(msg, isQuota);
    }
  }

  private async connectToInteraction(interactionId: string, authToken: string): Promise<void> {
    if (this.closed || !this.mediaStream || !this.audioElement) return;

    const clientAi = new GoogleGenAI({
      apiKey: authToken,
      apiVersion: "v1beta",
    });
    const transport = new InteractionWebRTCTransport({
      mediaStream: this.mediaStream,
      audioElement: this.audioElement,
    });
    if (this.muted) {
      transport.setAudioEnabled(false);
    }
    this.transport = transport;

    const conn = await clientAi.interactions.connect(interactionId, {
      transport,
      api_version: "v1beta",
    });
    if (this.closed) {
      try {
        conn.detach();
      } catch {
        // ignore
      }
      return;
    }

    this.connection = conn;
    this.callbacks.onStatus(this.muted ? "muted" : "live");
    void this.consumeEvents(conn, interactionId, authToken);
  }

  private async consumeEvents(
    conn: InteractionWebRTCConnection,
    interactionId: string,
    authToken: string
  ): Promise<void> {
    try {
      for await (const rawEvt of conn.receive()) {
        if (this.closed) break;
        const evt = rawEvt as unknown as Record<string, unknown>;
        const eventType = String(evt.event_type || "");

        if (eventType === "interaction.requires_reconnection") {
          try {
            conn.detach();
          } catch {
            // ignore
          }
          if (!this.closed) {
            this.callbacks.onStatus("connecting", "Reconnecting live WebRTC stream…");
            await this.connectToInteraction(interactionId, authToken);
          }
          return;
        }

        if (eventType === "output.audio.start") {
          this.callbacks.onAiSpeakingChange(true);
          continue;
        }

        if (eventType === "output.audio.stop") {
          this.callbacks.onAiSpeakingChange(false);
          continue;
        }

        if (eventType === "output.interrupted") {
          this.callbacks.onAiSpeakingChange(false);
          this.callbacks.onInterrupted?.();
          continue;
        }

        if (eventType === "interaction.status_update") {
          const st = String(evt.status || "");
          if (st === "idle" || st === "completed" || st === "cancelled") {
            this.callbacks.onAiSpeakingChange(false);
          }
          continue;
        }

        if (
          eventType === "output.transcript.start" ||
          eventType === "output.transcript.delta" ||
          eventType === "output.transcript.stop"
        ) {
          this.handleTranscriptEvent(eventType, evt);
          continue;
        }

        if (eventType === "function_call") {
          void this.handleFunctionCall(conn, evt);
          continue;
        }

        if (eventType === "error") {
          const errObj = (evt.error || {}) as Record<string, unknown>;
          const code = String(errObj.code || "");
          const message = String(errObj.message || code || "Gemini Live stream error");
          const isQuota = /rate_limit|quota|too_many_requests|429/i.test(`${code} ${message}`);
          this.callbacks.onStatus("error", message);
          this.callbacks.onQuotaOrError(message, isQuota);
        }
      }
    } catch (err) {
      if (this.closed) return;
      const msg = err instanceof Error ? err.message : "Live WebRTC stream disconnected.";
      const isQuota = /429|quota|rate_limit|too_many_requests/i.test(msg);
      this.callbacks.onStatus("error", msg);
      this.callbacks.onQuotaOrError(msg, isQuota);
    }
  }

  private handleTranscriptEvent(eventType: string, evt: Record<string, unknown>): void {
    const tid = String(evt.transcript_id || `${evt.source || "model"}-default`);
    const rawSource = String(evt.source || "model");
    const source: "user" | "model" = rawSource === "user" ? "user" : "model";
    const speaker: "trainee" | "customer" = source === "user" ? "trainee" : "customer";
    const chunkText = typeof evt.text === "string" ? evt.text : "";
    const transcriptionType = String(evt.transcription_type || "");

    const existing = this.transcriptBuffers.get(tid) || {
      source,
      text: "",
      finalized: false,
    };
    if (existing.finalized) return;

    if (eventType === "output.transcript.start") {
      existing.text = chunkText || existing.text;
    } else if (chunkText) {
      if (transcriptionType === "final") {
        existing.text = chunkText;
      } else {
        existing.text = existing.text ? `${existing.text}${chunkText}` : chunkText;
      }
    }
    this.transcriptBuffers.set(tid, existing);

    const cleaned = existing.text.trim();
    if (cleaned) {
      this.callbacks.onInterimTranscript(speaker, cleaned);
    }

    if (eventType === "output.transcript.stop" || transcriptionType === "final") {
      existing.finalized = true;
      this.transcriptBuffers.set(tid, existing);
      this.callbacks.onInterimTranscript(speaker, "");
      if (cleaned) {
        void syncLiveWebRTCTurn(this.sessionId, {
          speaker,
          transcript: cleaned,
        })
          .then((synced) => {
            if (!this.closed) {
              this.callbacks.onFinalizedTurn(synced);
            }
          })
          .catch(() => {
            // non-fatal sync error
          });
      }
    }
  }

  private async handleFunctionCall(
    conn: InteractionWebRTCConnection,
    evt: Record<string, unknown>
  ): Promise<void> {
    const callId = String(evt.call_id || "");
    const name = String(evt.name || "check_buyer_deal_state");
    const args =
      evt.arguments && typeof evt.arguments === "object"
        ? (evt.arguments as Record<string, unknown>)
        : {};
    try {
      const res = await executeLiveWebRTCToolCall(this.sessionId, {
        call_id: callId,
        name,
        arguments: args,
      });
      await conn.send({
        event_type: "function_result",
        call_id: callId,
        name,
        is_error: false,
        result: res.result,
      } as never);
    } catch (err) {
      try {
        await conn.send({
          event_type: "function_result",
          call_id: callId,
          name,
          is_error: true,
          result: { error: err instanceof Error ? err.message : "Gate check unavailable" },
        } as never);
      } catch {
        // ignore if channel closed
      }
    }
  }

  setMuted(nextMuted: boolean): boolean {
    this.muted = nextMuted;
    if (this.transport) {
      this.transport.setAudioEnabled(!nextMuted);
      this.callbacks.onStatus(nextMuted ? "muted" : "live");
    }
    return this.muted;
  }

  isMuted(): boolean {
    return this.muted;
  }

  async sendImmediateText(text: string): Promise<boolean> {
    const trimmed = text.trim();
    if (!trimmed || !this.connection || this.closed || this.isDuplex) {
      return false;
    }
    await this.connection.send({
      event_type: "input",
      content: [{ type: "text", text: trimmed }],
      mode: "immediate",
    } as never);
    const synced = await syncLiveWebRTCTurn(this.sessionId, {
      speaker: "trainee",
      transcript: trimmed,
      interrupted: true,
    });
    if (!this.closed) {
      this.callbacks.onFinalizedTurn(synced);
    }
    return true;
  }

  private stopLocalMedia(): void {
    if (this.mediaStream) {
      this.mediaStream.getTracks().forEach((t) => t.stop());
      this.mediaStream = null;
    }
    if (this.audioElement) {
      try {
        this.audioElement.pause();
        this.audioElement.srcObject = null;
        this.audioElement.remove();
      } catch {
        // ignore
      }
      this.audioElement = null;
    }
  }

  async close(): Promise<void> {
    if (this.closed) return;
    this.closed = true;
    this.callbacks.onAiSpeakingChange(false);
    const conn = this.connection;
    this.connection = null;
    this.transport = null;
    if (conn) {
      try {
        await conn.complete();
      } catch {
        try {
          conn.detach();
        } catch {
          // ignore
        }
      }
    }
    this.stopLocalMedia();
    this.callbacks.onStatus("closed");
  }
}
