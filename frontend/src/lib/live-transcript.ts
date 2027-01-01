/** Reduce incremental WebRTC events without collapsing overlapping speakers. */
type Speaker = "trainee" | "customer";
export type SpeechEvent = {
  event_type: string;
  transcript_id?: string;
  source?: string;
  text?: string;
  transcription_type?: string;
};

export type SpeechTurn = {
  speaker: Speaker;
  transcript: string;
  event_id: string;
  interrupted: boolean;
};

type Draft = {
  speaker: Speaker;
  committed: string;
  interim: string;
  interrupted: boolean;
};

export class LiveTranscript {
  private open = new Map<string, Draft>();
  private finished = new Set<string>();
  private order = new Map<string, SpeechTurn | null | undefined>();
  private sequence = 0;
  private anonymous: string | undefined;

  private readonly scope: string;
  private readonly preview: (speaker: Speaker, text: string) => void;
  private readonly commit: (turn: SpeechTurn) => void;

  review?: { start(): void; finish(confirmed: boolean): void };

  constructor(scope: string, preview: (speaker: Speaker, text: string) => void, commit: (turn: SpeechTurn) => void) {
    this.scope = scope;
    this.preview = preview;
    this.commit = commit;
  }

  accept(event: SpeechEvent) {
    if (event.event_type === "output.interrupted") {
      for (const [id, draft] of this.open) {
        if (draft.speaker === "customer") {
          draft.interrupted = true;
          this.finish(id, draft);
        }
      }
      return;
    }
    const start = event.event_type === "output.transcript.start";
    if (start && !event.transcript_id) {
      // Without an id, a new start supersedes the one anonymous stream.
      if (this.anonymous) this.flushOne(this.anonymous);
      this.anonymous = "local-" + ++this.sequence;
    }
    const id = event.transcript_id || this.anonymous;
    if (!id || this.finished.has(id)) return;
    let draft = this.open.get(id);
    if (!draft) {
      // Deltas and stops generally carry no source. Never guess a speaker.
      if (!start || (event.source !== "user" && event.source !== "model")) return;
      draft = {
        speaker: event.source === "user" ? "trainee" : "customer",
        committed: "", interim: "", interrupted: false,
      };
      if (draft.speaker === "trainee") this.review?.start();
      this.open.set(id, draft);
      this.order.set(id, undefined);
    }
    if (event.event_type === "output.transcript.stop") {
      this.finish(id, draft);
    } else if (event.event_type === "output.transcript.delta" && typeof event.text === "string") {
      if (event.transcription_type === "interim") {
        draft.interim = event.text;
      } else {
        draft.committed += event.text;
        draft.interim = "";
      }
      this.preview(draft.speaker, (draft.committed + draft.interim).trim());
    }
  }

  private finish(id: string, draft: Draft) {
    this.open.delete(id);
    if (this.anonymous === id) this.anonymous = undefined;
    this.finished.add(id);
    this.preview(draft.speaker, "");
    // Emphasis tags are sometimes split across native transcript deltas.
    // Remove presentation markup only. Keep spoken words and times verbatim.
    const transcript = (draft.speaker === "customer"
      ? draft.committed.replace(/<\/?(?:em|strong|emphasis)>/gi, "")
      : draft.committed).trim();
    if (draft.speaker === "trainee") this.review?.finish(Boolean(transcript));
    this.order.set(id, transcript ? { speaker: draft.speaker, event_id: this.scope + ":" + id,
      transcript, interrupted: draft.interrupted } : null);
    // A fast reply can finish before the speech recognizer closes the question.
    for (const [key, turn] of this.order) {
      if (turn === undefined) break;
      this.order.delete(key);
      if (turn) this.commit(turn);
    }
  }

  private flushOne(id: string) {
    const draft = this.open.get(id);
    if (!draft) return;
    if (draft.speaker === "customer") draft.interrupted = true;
    this.finish(id, draft);
  }

  flush() {
    for (const id of this.open.keys()) this.flushOne(id);
  }
}

/** One writer per interaction. Retry an ambiguous transport failure with the same id. */
export class TurnWriter {
  private pending = Promise.resolve();
  private failed = false;

  enqueue(write: () => Promise<void>, onFailure: () => void) {
    this.pending = this.pending.then(async () => {
      if (this.failed) return;
      try {
        await write();
      } catch (err) {
        if (err instanceof TypeError || (err instanceof Error && err.name === "TimeoutError")) {
          try { await write(); return; } catch { /* the UI must show this failure */ }
        }
        this.failed = true;
        onFailure();
      }
    });
    return this.pending;
  }

  async drain() {
    await this.pending;
    return !this.failed;
  }
}
