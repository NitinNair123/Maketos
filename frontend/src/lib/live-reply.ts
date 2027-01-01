/**
 * A late tool result can start a second output stream after the buyer has
 * answered a fee question. Keep the first complete answer and its audio
 * together. Never skip the permission check itself or a new seller turn.
 */
const opinion = /budget|बजट|(?:theek|thik)\s+(?:hai|rahega)|ठीक (?:है|रहेगा)|afford|fit[s]?\b|how does .+ sound/i;
const price = /₹|\b(?:rs|fees?|rupees?|price|cost|inr)\b|फ़?ीस|रुप[यए]|रूपी[सज़]|कीमत/i;
const action = /discount|pay|order|enrol|sign up|purchase|confirm|book|negotiat|buy|छूट|पेमेंट|भुगतान|खरीद|डिस्काउंट|बुक|कन्फर्म/i;

export class LiveReplyGuard {
  private feeOpinion = false;
  private checked = false;
  private answered = false;
  private audioEnded = false;
  private skipAudio = false;
  private skippedText = new Set<string>();

  begin() {
    this.feeOpinion = this.checked = this.answered = this.audioEnded = this.skipAudio = false;
  }

  committed(speaker: string, text: string, interrupted: boolean) {
    if (speaker === "trainee") {
      this.feeOpinion = price.test(text) && opinion.test(text) && !action.test(text);
    } else if (!interrupted && text.trim().split(/\s+/).length >= 4 && /[?!.।]\s*$/.test(text)) {
      this.answered = true;
    }
  }

  skip(evt: Record<string, unknown>) {
    const kind = evt.event_type;
    if (kind === "function_call" && evt.name === "check_buyer_deal_state") this.checked = true;
    const duplicate = this.feeOpinion && this.checked && this.answered && this.audioEnded;
    if (kind === "output.audio.start") this.skipAudio = duplicate;
    if (kind === "output.audio.stop") this.audioEnded = true;
    if (kind === "output.audio.start" || kind === "output.audio.append" || kind === "output.audio.stop") {
      return this.skipAudio;
    }
    const id = String(evt.transcript_id || "");
    if (duplicate && kind === "output.transcript.start" && evt.source === "model" && id) {
      this.skippedText.add(id);
    }
    if (!this.skippedText.has(id)) return false;
    if (kind === "output.transcript.stop") this.skippedText.delete(id);
    return true;
  }
}
