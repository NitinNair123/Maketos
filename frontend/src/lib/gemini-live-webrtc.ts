"use client";

import { canFailOver, type FailureStage } from "./voice-failover";
import { LiveEndpoint, LivePlayback, type LiveInput } from "./live-pcm";
import { LiveReplyGuard } from "./live-reply";
import { LiveFloor } from "./live-floor";
import { LiveReview } from "./live-review";
import { prepareInput, connectInput } from "./voice-input";
import { downsampleTo16k, encodeWav16BitMono } from "./audio-recorder";
import { LiveTranscript, TurnWriter, type SpeechEvent, type SpeechTurn } from "./live-transcript";
import {
  GoogleGenAI,
  type InteractionWebSocketConnection,
  type InteractionWebRTCConnection,
  InteractionWebRTCTransport,
} from "@google/genai";
import {
  ApiError,
  LiveWebRTCBootstrapResponse,
  LiveWebRTCSyncResponse,
  bootstrapLiveWebRTC,
  executeLiveWebRTCToolCall,
  syncLiveWebRTCTurn,
} from "@/lib/api";

type LiveConnection = InteractionWebRTCConnection | InteractionWebSocketConnection;

export type WebRTCConnectionStatus = "connecting" | "live" | "muted" | "error" | "closed";

export interface GeminiLiveWebRTCCallbacks {
  onStatus: (status: WebRTCConnectionStatus, detail?: string) => void;
  onAiSpeakingChange: (speaking: boolean) => void;
  onInterimTranscript: (speaker: "trainee" | "customer", text: string) => void;
  onFinalizedTurn: (synced: LiveWebRTCSyncResponse) => void;
  onInterrupted?: () => void;
  onReview?: (sample: Blob) => void;
  onReviewUnavailable?: () => void;
  onQuotaOrError: (message: string, isQuota: boolean, recoverable: boolean) => void;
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
  private connection: LiveConnection | null = null;
  private inputContext: AudioContext | null = null;
  private floor?: LiveFloor;
  private endpoint?: LiveEndpoint;
  private playback?: LivePlayback;
  private sendingFailed = false;
  private review?: LiveReview;
  private readonly reply = new LiveReplyGuard();
  private readonly writer = new TurnWriter();
  private readonly transcripts = new LiveTranscript(
    crypto.randomUUID(),
    (speaker, text) => { if (!this.closed) this.callbacks.onInterimTranscript(speaker, text); },
    (turn) => {
      this.reply.committed(turn.speaker, turn.transcript, turn.interrupted);
      void this.save(turn);
    },
  );

  private save(turn: SpeechTurn) {
    return this.writer.enqueue(async () => {
      const synced = await syncLiveWebRTCTurn(this.sessionId, turn);
      if (!this.closed) this.callbacks.onFinalizedTurn(synced);
    }, () => {
      if (this.closed) return;
      this.callbacks.onQuotaOrError("The transcript stopped saving. Your review may be incomplete.", false, false);
      void this.close();
    });
  }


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
    this.callbacks.onStatus("connecting", "Connecting your microphone…");

    let stage: FailureStage = "microphone";
    try {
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

      // A denied mic must not consume a provider session. Keep the track
      // disabled locally until a scoped connection is actually available.
      this.mediaStream.getAudioTracks().forEach(track => { track.enabled = false; });
      stage = "bootstrap";
      const boot = await bootstrapLiveWebRTC(this.sessionId, this.modeOverride);
      if (this.closed) return;
      this.bootstrapInfo = boot;
      this.isDuplex = Boolean(boot.is_duplex);

      this.mediaStream.getAudioTracks().forEach(track => { track.enabled = !this.muted; });
      const audioEl = document.createElement("audio");
      audioEl.autoplay = true;
      audioEl.setAttribute("playsinline", "true");
      audioEl.style.display = "none";
      document.body.appendChild(audioEl);
      this.audioElement = audioEl;

      stage = "transport";
      await this.connectToInteraction(boot.interaction_id, boot.auth_token);
    } catch (err) {
      if (this.closed) return;
      const msg = err instanceof Error ? err.message : "Could not connect Gemini Live WebRTC.";
      const isQuota = /429|quota|rate.?limit|exceeded/i.test(msg);
      this.callbacks.onStatus("error", msg);
      this.callbacks.onQuotaOrError(msg, isQuota, canFailOver(stage, msg, err instanceof ApiError ? err.status : undefined));
      await this.close();
    }
  }

  private async connectToInteraction(interactionId: string, authToken: string): Promise<void> {
    if (this.closed || !this.mediaStream || !this.audioElement) return;

    const clientAi = new GoogleGenAI({
      apiKey: authToken,
      apiVersion: "v1beta",
    });
    let conn: LiveConnection;
    const pcm = this.bootstrapInfo?.audio_transport === "pcm" && !this.isDuplex;
    if (pcm) {
      conn = await clientAi.interactions.connect(interactionId, {
        transport: "websocket", api_version: "v1beta",
      });
    } else {
      const transport = new InteractionWebRTCTransport({
        mediaStream: this.mediaStream,
        audioElement: this.audioElement,
      });
      if (this.muted) transport.setAudioEnabled(false);
      this.transport = transport;
      conn = await clientAi.interactions.connect(interactionId, {
        transport, api_version: "v1beta",
      });
    }
    if (this.closed) {
      try {
        conn.detach();
      } catch {
        // ignore
      }
      return;
    }

    this.reply.begin();
    this.connection = conn;
    if (!this.inputContext && (!this.isDuplex || (this.callbacks.onReview && !this.reviewStopped))) {
      await this.attachInput(this.mediaStream, pcm);
      if (this.closed || this.sendingFailed) return;
    }
    this.callbacks.onStatus(this.muted ? "muted" : "live");
    void this.consumeEvents(conn, interactionId, authToken);
  }

  private async consumeEvents(
    conn: LiveConnection,
    interactionId: string,
    authToken: string
  ): Promise<void> {
    try {
      for await (const rawEvt of conn.receive()) {
        if (this.closed) break;
        const evt = rawEvt as unknown as Record<string, unknown>;
        const eventType = String(evt.event_type || "");
        if (this.playback && this.reply.skip(evt)) continue;

        if (eventType === "interaction.requires_reconnection") {
          try {
            conn.detach();
          } catch {
            // ignore
          }
          if (!this.closed) {
            this.connection = null;
            this.endpoint?.reset();
            this.playback?.interrupt();
            this.callbacks.onStatus("connecting", "Reconnecting live stream…");
            await this.connectToInteraction(interactionId, authToken);
          }
          return;
        }

        if (eventType === "output.audio.start") {
          if (this.playback) this.playback.begin(String(evt.mime_type || ""));
          else this.callbacks.onAiSpeakingChange(true);
          continue;
        }

        if (eventType === "output.audio.append") {
          if (!this.endpoint?.active && typeof evt.data === "string") this.playback?.append(evt.data);
          continue;
        }

        if (eventType === "output.audio.stop") {
          if (!this.playback) this.callbacks.onAiSpeakingChange(false);
          continue;
        }

        if (eventType === "output.interrupted") {
          this.playback?.interrupt();
          this.transcripts.accept({event_type: eventType});
          this.callbacks.onAiSpeakingChange(false);
          this.callbacks.onInterrupted?.();
          continue;
        }

        if (eventType === "interaction.status_update") {
          const st = String(evt.status || "");
          if (!this.playback && (st === "idle" || st === "completed" || st === "cancelled")) {
            this.callbacks.onAiSpeakingChange(false);
          }
          continue;
        }

        if (
          eventType === "output.transcript.start" ||
          eventType === "output.transcript.delta" ||
          eventType === "output.transcript.stop"
        ) {
          this.transcripts.accept(evt as SpeechEvent);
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
          this.callbacks.onQuotaOrError(message, isQuota, canFailOver("transport", message));
          await this.close();
          return;
        }
      }
      if (!this.closed) throw new Error("Live audio disconnected. Switch voice mode to continue.");
    } catch (err) {
      if (this.closed) return;
      const msg = err instanceof Error ? err.message : "Live WebRTC stream disconnected.";
      const isQuota = /429|quota|rate_limit|too_many_requests/i.test(msg);
      this.callbacks.onStatus("error", msg);
      this.callbacks.onQuotaOrError(msg, isQuota, canFailOver("transport", msg));
      await this.close();
    }
  }

  private async handleFunctionCall(
    conn: LiveConnection,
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
      if (conn === this.connection && name === "check_buyer_deal_state") {
        this.reply.decision(callId, res.result);
      }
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

  private reviewStopped = false;

  private failAudio() {
    if (this.sendingFailed || this.closed) return;
    this.sendingFailed = true;
    this.callbacks.onQuotaOrError("Live audio was interrupted.", false, true);
    void this.close();
  }

  private sendAudio(event: LiveInput) {
    const conn = this.connection;
    if (!conn || this.closed || this.sendingFailed) return;
    void conn.send(event).catch(() => {
      if (conn === this.connection) this.failAudio();
    });
  }

  private async attachInput(stream: MediaStream, pcm: boolean) {
    const failed = () => {
      if (this.closed) return;
      const report = this.callbacks.onReview && !this.reviewStopped;
      this.detachInput();
      if (report) this.callbacks.onReviewUnavailable?.();
      if (pcm) this.failAudio();
    };
    try {
      const ctx = this.inputContext = new AudioContext();
      await Promise.all([ctx.resume(), prepareInput(ctx)]);
      if (this.closed || ctx !== this.inputContext) return;
      // Duplex intentionally allows simultaneous speech. A1 yields locally.
      if (pcm) {
        const playback = this.playback = new LivePlayback(ctx, active => this.callbacks.onAiSpeakingChange(active));
        this.endpoint = new LiveEndpoint(ctx.sampleRate, () => {
          this.reply.begin();
          playback.interrupt();
          this.sendAudio({ event_type: "input.audio.activity_start" });
        }, frame => {
          const samples = downsampleTo16k([frame], ctx.sampleRate);
          const data = Int16Array.from(samples, x => Math.min(32767, Math.max(-32768, x * 32768)));
          this.sendAudio({ event_type: "input.audio.append", data: btoa(String.fromCharCode(...new Uint8Array(data.buffer))) });
        }, () => this.sendAudio({ event_type: "input.audio.activity_end" }));
      } else if (!this.isDuplex) {
        this.floor = new LiveFloor(ctx.sampleRate, held => {
          if (this.audioElement) this.audioElement.muted = held;
        });
      }
      if (this.callbacks.onReview && !this.reviewStopped) {
        this.review = new LiveReview(ctx.sampleRate, frames => {
          if (this.reviewStopped) return;
          try {
            this.callbacks.onReview?.(encodeWav16BitMono(downsampleTo16k(frames, ctx.sampleRate)));
          } catch {
            this.stopReview();
            this.callbacks.onReviewUnavailable?.();
          }
        });
        this.transcripts.review = this.review;
        this.review.setMuted(this.muted);
      }
      connectInput(ctx, stream, { push: frame => {
        if (this.closed || this.muted || !this.connection) return;
        this.endpoint?.push(frame, Boolean(this.playback?.playing));
        this.floor?.push(frame);
        this.review?.push(frame);
      } }, failed);
    } catch { failed(); }
  }

  private detachInput() {
    this.endpoint?.reset();
    this.endpoint = undefined;
    this.playback?.interrupt();
    this.playback = undefined;
    this.floor?.reset();
    this.floor = undefined;
    this.stopReview();
    void this.inputContext?.close().catch(() => {});
    this.inputContext = null;
  }

  stopReview() {
    this.reviewStopped = true;
    this.review?.setMuted(true);
    this.review = undefined;
    this.transcripts.review = undefined;
  }

  setMuted(nextMuted: boolean): boolean {
    this.floor?.reset();
    this.review?.setMuted(nextMuted);
    this.muted = nextMuted;
    if (this.endpoint) {
      this.endpoint.reset();
      this.mediaStream?.getAudioTracks().forEach(track => { track.enabled = !nextMuted; });
      if (nextMuted) this.sendAudio({ event_type: "input.audio.stop" });
      if (this.connection) this.callbacks.onStatus(nextMuted ? "muted" : "live");
    } else if (this.transport) {
      this.transport.setAudioEnabled(!nextMuted);
      if (this.connection) this.callbacks.onStatus(nextMuted ? "muted" : "live");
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
    this.reply.begin();
    this.reply.committed("trainee", trimmed, false);
    await this.connection.send({
      event_type: "input",
      content: [{ type: "text", text: trimmed }],
      mode: "immediate",
    } as never);
    await this.save({
      speaker: "trainee", transcript: trimmed, interrupted: false,
      event_id: "typed:" + crypto.randomUUID(),
    });
    return this.writer.drain();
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

  async close(): Promise<boolean> {
    if (this.closed) return this.writer.drain();
    this.closed = true;
    // Release the mic before waiting for any network round trip.
    this.stopLocalMedia();
    this.transcripts.flush();
    this.detachInput();
    this.callbacks.onAiSpeakingChange(false);
    const conn = this.connection;
    this.connection = null;
    this.transport = null;
    if (conn) {
      try {
        await Promise.race([
          conn.complete(),
          new Promise((_, reject) => setTimeout(() => reject(new Error("Close timed out")), 1500)),
        ]);
      } catch {
        try {
          conn.detach();
        } catch {
          // ignore
        }
      }
    }
    this.callbacks.onStatus("closed");
    return this.writer.drain();
  }
}
