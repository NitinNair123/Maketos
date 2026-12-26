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
      <section className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-slate-900">
              Dictate Post-Call CRM Notes{" "}
              <span className="ml-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-700">
                Sarvam Dictate
              </span>
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              Speak a quick post-call reflection (up to 30s) — fillers are cleaned automatically into crisp CRM notes.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Dictation language"
              value={dictateLang}
              onChange={(e) => onDictateLangChange(e.target.value)}
              className="rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-900 outline-none focus:border-sky-500"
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
                  ? "animate-pulse bg-rose-600 text-white hover:bg-rose-700"
                  : "bg-slate-900 text-white hover:bg-slate-800"
              }`}
            >
              {recordingNote ? "Stop & Transcribe" : dictating ? "Formatting..." : "Record Voice Note"}
            </button>
            <label className="cursor-pointer rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50">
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
          <p role="alert" className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-700">
            {dictateError}
          </p>
        )}

        {dictatedNotes.length > 0 && (
          <div className="mt-4 space-y-2.5">
            {dictatedNotes.map((n) => (
              <div key={n.id} className="rounded-2xl border border-slate-200 bg-slate-50 p-3.5 text-xs">
                <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-500">
                  <span className="font-mono">
                    {n.provider === "sarvam_dictate" ? "Sarvam Dictate" : n.provider} · {n.language_code} · {n.latency_ms}ms
                  </span>
                  <div className="flex items-center gap-2">
                    {n.raw_transcript && n.raw_transcript !== n.formatted_text && (
                      <button
                        type="button"
                        onClick={() => onToggleRawDictation(showRawDictationId === n.id ? null : n.id)}
                        className="font-medium text-sky-700 hover:underline"
                      >
                        {showRawDictationId === n.id ? "Hide Raw" : "Compare Raw"}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onCopyNote(n.id, n.formatted_text)}
                      className="rounded-md border border-slate-200 bg-white px-2 py-0.5 font-medium text-slate-700 hover:bg-slate-100"
                    >
                      {copiedNoteId === n.id ? "Copied!" : "Copy"}
                    </button>
                  </div>
                </div>
                <p className="whitespace-pre-wrap leading-relaxed text-slate-900">
                  {n.formatted_text || "(No speech detected)"}
                </p>
                {showRawDictationId === n.id && (
                  <p className="mt-2 rounded-lg border border-slate-200 bg-white p-2 text-[11px] italic text-slate-600">
                    Raw: {n.raw_transcript}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Sarvam Voice Agents (Samvaad) — Coach Webhook & Blueprint */}
      <section className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-slate-900">
              Sarvam Voice Agents (Samvaad){" "}
              <span className="ml-1.5 rounded-full border border-sky-200 bg-sky-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-sky-700">
                Coach Webhook
              </span>
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              HMAC-verified API tools (<span className="font-mono text-slate-800">/api/voice-agents/webhook</span>) &amp; ready-to-import Samvaad blueprint for inbound/outbound coach warm-up calls.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={samvaadLoading}
              onClick={onPlaySpokenCoachDebrief}
              className="rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-slate-800 disabled:opacity-40"
            >
              {samvaadLoading ? "Speaking..." : "Play Spoken Coach Debrief"}
            </button>
            <button
              type="button"
              disabled={samvaadLoading}
              onClick={onTestSamvaadTool}
              className="rounded-xl border border-sky-300 bg-sky-50 px-3.5 py-2 text-xs font-semibold text-sky-900 transition hover:bg-sky-100 disabled:opacity-40"
            >
              {samvaadLoading ? "Calling..." : "Test Coach Webhook"}
            </button>
            <button
              type="button"
              disabled={samvaadLoading}
              onClick={onCopySamvaadBlueprint}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-40"
            >
              {samvaadCopied ? "Blueprint Copied!" : "Copy Agent Blueprint"}
            </button>
          </div>
        </div>
        {(samvaadSummary || coachScriptFallback) && (
          <p className="mt-3 rounded-xl border border-sky-200 bg-sky-50/70 px-3.5 py-2.5 text-xs text-sky-900">
            {samvaadSummary || coachScriptFallback}
          </p>
        )}
      </section>

      {/* Private Cowork — Send Follow-Up */}
      <section className="animate-fade-up rounded-3xl border border-slate-200/90 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-slate-900">
              Cowork — Send Follow-Up{" "}
              <span className="ml-1.5 rounded-full border border-sky-200 bg-sky-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-sky-700">
                Private Action Copilot
              </span>
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              Draft and dispatch post-call Email, WhatsApp, or Calendar follow-ups grounded in this call.
            </p>
          </div>
          <div className="inline-flex rounded-xl border border-slate-200 bg-slate-100 p-1 text-[11px]">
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
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-600 hover:text-slate-900"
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
            className="min-w-[220px] flex-1 rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-sky-500 focus:outline-none disabled:opacity-40"
          />
          <input
            type="email"
            value={coworkRecipientEmail}
            onChange={(e) => onCoworkRecipientEmailChange(e.target.value)}
            disabled={coworkLoading}
            placeholder="Recipient email (optional)"
            className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-sky-500 focus:outline-none disabled:opacity-40 sm:w-52"
          />
          <button
            type="submit"
            disabled={coworkLoading || !coworkInstruction.trim()}
            className="rounded-xl border border-sky-300 bg-sky-50 px-3.5 py-2 text-xs font-semibold text-sky-900 transition hover:bg-sky-100 disabled:opacity-40"
          >
            {coworkLoading ? "Drafting..." : "Send via Cowork"}
          </button>
        </form>

        {coworkError && (
          <p role="alert" className="mt-2.5 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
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
