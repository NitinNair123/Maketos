"use client";

import { CoworkActionItem, DictatedNote } from "@/lib/api";
import { CoworkActionList } from "@/components/StudioVoiceAndCoworkPanel";

export interface DebriefLanguageOption {
  code: string;
  label: string;
}

export interface DebriefIntegrationsCardProps {
  translateLanguages: DebriefLanguageOption[];
  // Sarvam Dictate props
  dictateLang: string;
  onDictateLangChange: (lang: string) => void;
  dictating: boolean;
  recordingNote: boolean;
  dictateError: string | null;
  dictatedNotes: DictatedNote[];
  showRawDictationId: string | null;
  onToggleRawDictation: (id: string | null) => void;
  copiedNoteId: string | null;
  onCopyNote: (id: string, text: string) => void;
  onToggleRecordNote: () => void;
  onUploadNoteFile: (file: File) => void;
  // Sarvam Voice Agents (Samvaad) & Private Cowork Follow-Up props
  samvaadLoading: boolean;
  samvaadSummary: string | null;
  coachScriptFallback?: string | null;
  samvaadCopied: boolean;
  onPlaySpokenCoachDebrief: () => void;
  onTestSamvaadTool: () => void;
  onCopySamvaadBlueprint: () => void;
  prospectFirstName: string;
  coworkLoading: boolean;
  coworkError: string | null;
  coworkActions: CoworkActionItem[];
  coworkInstruction: string;
  onCoworkInstructionChange: (val: string) => void;
  coworkChannel: "auto" | "email" | "whatsapp" | "calendar";
  onCoworkChannelChange: (ch: "auto" | "email" | "whatsapp" | "calendar") => void;
  coworkRecipientEmail: string;
  onCoworkRecipientEmailChange: (val: string) => void;
  copiedCoworkActionId: string | null;
  onCopyCoworkAction: (id: string, text: string) => void;
  onExecuteCoworkAction: (
    instructionOverride?: string,
    channelOverride?: "auto" | "email" | "whatsapp" | "calendar"
  ) => void;
}

export function DebriefIntegrationsCard({
  translateLanguages,
  dictateLang,
  onDictateLangChange,
  dictating,
  recordingNote,
  dictateError,
  dictatedNotes,
  showRawDictationId,
  onToggleRawDictation,
  copiedNoteId,
  onCopyNote,
  onToggleRecordNote,
  onUploadNoteFile,
  samvaadLoading,
  samvaadSummary,
  coachScriptFallback,
  samvaadCopied,
  onPlaySpokenCoachDebrief,
  onTestSamvaadTool,
  onCopySamvaadBlueprint,
  prospectFirstName,
  coworkLoading,
  coworkError,
  coworkActions,
  coworkInstruction,
  onCoworkInstructionChange,
  coworkChannel,
  onCoworkChannelChange,
  coworkRecipientEmail,
  onCoworkRecipientEmailChange,
  copiedCoworkActionId,
  onCopyCoworkAction,
  onExecuteCoworkAction,
}: DebriefIntegrationsCardProps) {
  return (
    <>
      {/* Sarvam Dictate — Post-Call Voice CRM Notes */}
      <section className="surface-card animate-fade-up rounded-3xl border-emerald-400/25 p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-white">
              Dictate Post-Call CRM Notes{" "}
              <span className="ml-1.5 rounded-full border border-emerald-400/35 bg-emerald-500/15 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-emerald-200">
                Sarvam Dictate
              </span>
            </h2>
            <p className="mt-1 text-xs text-slate-300">
              Speak a quick post-call reflection (up to 30s) — fillers are cleaned automatically into crisp CRM notes.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Dictation language"
              value={dictateLang}
              onChange={(e) => onDictateLangChange(e.target.value)}
              className="input-field rounded-lg px-2.5 py-1.5 text-xs"
            >
              <option value="auto">Auto-Detect</option>
              <option value="hinglish">Hinglish</option>
              <option value="en-IN">English (IN)</option>
              {translateLanguages.map((tl) => (
                <option key={tl.code} value={tl.code}>
                  {tl.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={dictating}
              onClick={onToggleRecordNote}
              className={`rounded-xl px-3.5 py-2 text-xs font-semibold transition disabled:opacity-40 ${
                recordingNote
                  ? "animate-pulse border border-rose-400/55 bg-rose-500/25 text-rose-100"
                  : "border border-emerald-400/40 bg-emerald-500/20 text-emerald-100 hover:bg-emerald-500/30"
              }`}
            >
              {recordingNote ? "Stop & Transcribe" : dictating ? "Formatting..." : "Record Voice Note"}
            </button>
            <label className="btn-glass cursor-pointer rounded-xl px-3 py-2 text-xs font-medium">
              Upload Audio
              <input
                type="file"
                accept="audio/*,.wav,.mp3,.webm,.m4a,.ogg"
                className="hidden"
                disabled={dictating}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) onUploadNoteFile(f);
                  e.target.value = "";
                }}
              />
            </label>
          </div>
        </div>

        {dictateError && (
          <p role="alert" className="mt-3 rounded-xl border border-rose-400/35 bg-rose-500/12 px-3.5 py-2 text-xs text-rose-200">
            {dictateError}
          </p>
        )}

        {dictatedNotes.length > 0 && (
          <div className="mt-4 space-y-2.5">
            {dictatedNotes.map((n) => (
              <div key={n.id} className="surface-recessed rounded-2xl p-3.5 text-xs">
                <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                  <span className="font-mono">
                    {n.provider === "sarvam_dictate" ? "Sarvam Dictate" : n.provider} · {n.language_code} · {n.latency_ms}ms
                  </span>
                  <div className="flex items-center gap-2">
                    {n.raw_transcript && n.raw_transcript !== n.formatted_text && (
                      <button
                        type="button"
                        onClick={() => onToggleRawDictation(showRawDictationId === n.id ? null : n.id)}
                        className="text-sky-300 hover:underline"
                      >
                        {showRawDictationId === n.id ? "Hide Raw" : "Compare Raw"}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onCopyNote(n.id, n.formatted_text)}
                      className="btn-glass rounded-md px-2 py-0.5 text-[11px]"
                    >
                      {copiedNoteId === n.id ? "Copied!" : "Copy"}
                    </button>
                  </div>
                </div>
                <p className="whitespace-pre-wrap leading-relaxed text-slate-100">
                  {n.formatted_text || "(No speech detected)"}
                </p>
                {showRawDictationId === n.id && (
                  <p className="mt-2 rounded-lg border border-slate-400/15 bg-slate-950/40 p-2.5 text-xs italic text-slate-300">
                    Raw: {n.raw_transcript}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Sarvam Voice Agents (Samvaad) — Coach Webhook & Blueprint */}
      <section className="surface-card animate-fade-up rounded-3xl border-sky-400/25 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-white">
              Sarvam Voice Agents (Samvaad){" "}
              <span className="ml-1.5 rounded-full border border-sky-400/35 bg-sky-500/15 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-sky-200">
                Coach Webhook
              </span>
            </h2>
            <p className="mt-1 text-xs text-slate-300">
              HMAC-verified API tools (<span className="font-mono text-slate-200">/api/voice-agents/webhook</span>) &amp; ready-to-import Samvaad blueprint for inbound/outbound coach warm-up calls.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={samvaadLoading}
              onClick={onPlaySpokenCoachDebrief}
              className="rounded-xl border border-emerald-400/40 bg-emerald-500/20 px-3.5 py-2 text-xs font-semibold text-emerald-100 transition hover:bg-emerald-500/30 disabled:opacity-40"
            >
              {samvaadLoading ? "Speaking..." : "Play Spoken Coach Debrief"}
            </button>
            <button
              type="button"
              disabled={samvaadLoading}
              onClick={onTestSamvaadTool}
              className="rounded-xl border border-sky-400/40 bg-sky-500/20 px-3.5 py-2 text-xs font-semibold text-sky-100 transition hover:bg-sky-500/30 disabled:opacity-40"
            >
              {samvaadLoading ? "Calling..." : "Test Coach Webhook"}
            </button>
            <button
              type="button"
              disabled={samvaadLoading}
              onClick={onCopySamvaadBlueprint}
              className="btn-glass rounded-xl px-3 py-2 text-xs font-medium disabled:opacity-40"
            >
              {samvaadCopied ? "Blueprint Copied!" : "Copy Agent Blueprint"}
            </button>
          </div>
        </div>
        {(samvaadSummary || coachScriptFallback) && (
          <p className="surface-recessed mt-3 rounded-xl border-sky-400/25 px-3.5 py-2.5 text-xs leading-relaxed text-sky-100">
            {samvaadSummary || coachScriptFallback}
          </p>
        )}
      </section>

      {/* Private Cowork — Prepare Follow-Up */}
      <section className="surface-card animate-fade-up rounded-3xl border-cyan-400/25 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-white">
              Cowork — Prepare Follow-Up{" "}
              <span className="ml-1.5 rounded-full border border-cyan-400/35 bg-cyan-500/15 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-cyan-200">
                Private Action Copilot
              </span>
            </h2>
            <p className="mt-1 text-xs text-slate-300">
              Prepare an unsent draft. For an agreed callback, select Calendar and enter “Schedule what we agreed”. Times use IST.
            </p>
          </div>
          <div className="surface-recessed inline-flex rounded-xl p-1 text-xs">
            {(
              [
                { id: "email", label: "Email" },
                { id: "whatsapp", label: "WhatsApp" },
                { id: "calendar", label: "Calendar" },
              ] as const
            ).map((ch) => {
              const active = coworkChannel === ch.id;
              return (
                <button
                  key={ch.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onCoworkChannelChange(ch.id)}
                  className={`rounded-lg px-2.5 py-1 font-semibold transition ${
                    active
                      ? "bg-cyan-500/25 text-cyan-100"
                      : "text-slate-300 hover:text-white"
                  }`}
                >
                  {ch.label}
                </button>
              );
            })}
          </div>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            onExecuteCoworkAction();
          }}
          className="mt-3 flex flex-wrap items-center gap-2"
        >
          <input
            type="text"
            value={coworkInstruction}
            onChange={(e) => onCoworkInstructionChange(e.target.value)}
            disabled={coworkLoading}
            placeholder={`Tell Cowork what to send to ${prospectFirstName}...`}
            aria-label="Cowork instruction"
            className="input-field min-w-[220px] flex-1 rounded-xl px-3 py-2 text-xs disabled:opacity-40"
          />
          <input
            type="email"
            value={coworkRecipientEmail}
            onChange={(e) => onCoworkRecipientEmailChange(e.target.value)}
            disabled={coworkLoading}
            placeholder="Recipient email (optional)"
            aria-label="Recipient email"
            className="input-field w-full rounded-xl px-3 py-2 text-xs disabled:opacity-40 sm:w-52"
          />
          <button
            type="submit"
            disabled={coworkLoading || !coworkInstruction.trim()}
            className="rounded-xl border border-cyan-400/45 bg-cyan-500/20 px-3.5 py-2 text-xs font-semibold text-cyan-100 transition hover:bg-cyan-500/30 disabled:opacity-40"
          >
            {coworkLoading ? "Drafting..." : "Prepare draft"}
          </button>
        </form>

        {coworkError && (
          <p role="alert" className="mt-2.5 rounded-xl border border-rose-400/35 bg-rose-500/12 px-3 py-2 text-xs text-rose-200">
            {coworkError}
          </p>
        )}

        <CoworkActionList
          actions={coworkActions}
          prospectFirstName={prospectFirstName}
          copiedActionId={copiedCoworkActionId}
          onCopyAction={onCopyCoworkAction}
        />
      </section>
    </>
  );
}
