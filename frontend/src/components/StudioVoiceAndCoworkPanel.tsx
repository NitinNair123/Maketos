"use client";

import { ClonedVoiceItem, CoworkActionItem } from "@/lib/api";

export interface StudioCustomVoicePanelProps {
  clonedVoices: ClonedVoiceItem[];
  selectedCustomVoiceId: string;
  onSelectCustomVoice: (voiceId: string) => void;
  voiceCloneName: string;
  onVoiceCloneNameChange: (name: string) => void;
  voiceCloneFile: File | null;
  onVoiceCloneFileChange: (file: File | null) => void;
  cloningVoice: boolean;
  deletingVoiceId: string | null;
  voiceCloneError: string | null;
  voiceCloneStatus: string | null;
  onCloneVoice: () => void;
  onDeleteClonedVoice: (voiceId: string) => void;
}

export function StudioCustomVoicePanel({
  clonedVoices,
  selectedCustomVoiceId,
  onSelectCustomVoice,
  voiceCloneName,
  onVoiceCloneNameChange,
  voiceCloneFile,
  onVoiceCloneFileChange,
  cloningVoice,
  deletingVoiceId,
  voiceCloneError,
  voiceCloneStatus,
  onCloneVoice,
  onDeleteClonedVoice,
}: StudioCustomVoicePanelProps) {
  return (
    <div className="rounded-2xl border border-fuchsia-500/20 bg-fuchsia-500/[0.04] p-3.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="font-semibold text-fuchsia-200">
            Content Studio — Custom Buyer Voice
          </span>
          <p className="mt-0.5 text-[10px] text-zinc-400">
            Upload a 10–15s audio clip to clone a buyer voice, or keep the default persona voice.
          </p>
        </div>
        <span className="rounded-full border border-fuchsia-500/30 bg-fuchsia-500/10 px-2 py-0.5 font-mono text-[10px] text-fuchsia-200">
          {selectedCustomVoiceId ? "Custom" : "Default"}
        </span>
      </div>

      <div className="mt-2.5 flex flex-wrap gap-1.5">
        <button
          type="button"
          onClick={() => onSelectCustomVoice("")}
          className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
            !selectedCustomVoiceId
              ? "border-sky-300/50 bg-sky-400/20 text-white"
              : "border-sky-200/[0.18] bg-[#082242]/58 text-zinc-400 hover:text-zinc-200"
          }`}
        >
          Default Persona Voice
        </button>
        {clonedVoices.map((v) => {
          const isSelected = selectedCustomVoiceId === v.voice_id;
          return (
            <div
              key={v.voice_id}
              className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] ${
                isSelected
                  ? "border-fuchsia-400/60 bg-fuchsia-500/20 text-white"
                  : "border-sky-200/[0.18] bg-[#082242]/58 text-zinc-300"
              }`}
            >
              <button
                type="button"
                onClick={() => onSelectCustomVoice(v.voice_id)}
                className="font-medium hover:underline"
              >
                {v.name}
              </button>
              <button
                type="button"
                aria-label={`Delete voice ${v.name}`}
                disabled={deletingVoiceId === v.voice_id}
                onClick={() => onDeleteClonedVoice(v.voice_id)}
                className="ml-0.5 text-zinc-400 transition hover:text-rose-300 disabled:opacity-40"
              >
                ×
              </button>
            </div>
          );
        })}
      </div>

      <div className="mt-2.5 flex flex-wrap items-center gap-2">
        <input
          type="text"
          value={voiceCloneName}
          onChange={(e) => onVoiceCloneNameChange(e.target.value)}
          placeholder="Voice name (e.g. Tough CFO)"
          maxLength={80}
          className="min-w-[140px] flex-1 rounded-lg border border-sky-200/[0.22] bg-[#082242]/58 px-2.5 py-1.5 text-[11px] text-zinc-100 placeholder:text-zinc-500 focus:border-fuchsia-500 focus:outline-none"
        />
        <label className="cursor-pointer rounded-lg border border-sky-200/[0.24] bg-white/[0.04] px-2.5 py-1.5 text-[11px] font-medium text-zinc-200 transition hover:bg-white/[0.09]">
          {voiceCloneFile ? voiceCloneFile.name.slice(0, 14) : "Choose Clip"}
          <input
            type="file"
            accept="audio/*,.wav,.mp3,.m4a,.webm,.ogg"
            className="sr-only"
            onChange={(e) => {
              const f = e.target.files?.[0] || null;
              onVoiceCloneFileChange(f);
            }}
          />
        </label>
        <button
          type="button"
          disabled={!voiceCloneFile || !voiceCloneName.trim() || cloningVoice}
          onClick={onCloneVoice}
          className="rounded-lg border border-fuchsia-500/40 bg-fuchsia-500/20 px-2.5 py-1.5 text-[11px] font-semibold text-fuchsia-100 transition hover:bg-fuchsia-500/30 disabled:opacity-40"
        >
          {cloningVoice ? "Cloning..." : "Clone"}
        </button>
      </div>

      {voiceCloneError && (
        <p role="alert" className="mt-2 text-[11px] text-rose-300">
          {voiceCloneError}
        </p>
      )}
      {voiceCloneStatus && (
        <p className="mt-2 text-[11px] text-emerald-300">{voiceCloneStatus}</p>
      )}
    </div>
  );
}

export function downloadCoworkIcs(action: CoworkActionItem) {
  if (!action.ics_content || typeof window === "undefined") return;
  const blob = new Blob([action.ics_content], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  const safeName = (action.subject || "demo-invite")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 48);
  a.download = `${safeName || "cowork-event"}.ics`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export interface CoworkActionListProps {
  actions: CoworkActionItem[];
  prospectFirstName: string;
  copiedActionId: string | null;
  onCopyAction: (id: string, text: string) => void;
  compact?: boolean;
}

export function CoworkActionList({
  actions,
  prospectFirstName,
  copiedActionId,
  onCopyAction,
  compact = false,
}: CoworkActionListProps) {
  if (actions.length === 0) return null;
  return (
    <div className={compact ? "space-y-2" : "mt-3 space-y-2.5"}>
      {actions.map((act) => {
        const copyText = act.subject ? `Subject: ${act.subject}\n\n${act.body}` : act.body;
        const channelLabel =
          act.channel === "whatsapp"
            ? "WhatsApp"
            : act.channel === "calendar"
            ? "Calendar"
            : act.channel === "private" ? "Private" : "Email";
        const channelTone =
          act.channel === "whatsapp"
            ? "border-emerald-500/35 bg-emerald-500/12 text-emerald-200"
            : act.channel === "calendar"
            ? "border-amber-500/35 bg-amber-500/12 text-amber-200"
            : "border-cyan-500/35 bg-cyan-500/12 text-cyan-200";
        return (
          <div
            key={act.id}
            className="rounded-xl border border-sky-200/[0.18] bg-[#082242]/74 p-2.5 text-[11px]"
          >
            <div className="flex flex-wrap items-center justify-between gap-1.5">
              <div className="flex flex-wrap items-center gap-1.5">
                <span
                  className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold ${channelTone}`}
                >
                  {channelLabel}
                </span>
                {act.recipient_email && (
                  <span className="truncate font-mono text-[10px] text-zinc-400">
                    {act.recipient_email}
                  </span>
                )}
              </div>
              {!act.buyer_notified && <span className="text-zinc-300">
                {act.status === "cancelled" ? "Cancelled" : act.status === "private" ? "Only you" : act.status === "already_shared" ? "Already shared" : "Draft · Not sent"}
              </span>}
              {act.buyer_notified && (
                <span className="rounded-full border border-emerald-500/35 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-200">
                  Shared with {prospectFirstName} in simulation
                </span>
              )}
            </div>
            {!!act.shared_files?.length && <div className="mt-1 break-all text-cyan-200">
              {act.shared_files.join(" · ")} · Message draft unsent
            </div>}
            {act.subject && (
              <div className="mt-1.5 truncate font-semibold text-zinc-100">{act.subject}</div>
            )}
            <p
              className={`mt-1 whitespace-pre-wrap break-words leading-snug text-zinc-300 ${
                compact ? "line-clamp-3 text-[10px]" : "text-[11px]"
              }`}
            >
              {act.body || act.summary_for_buyer}
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {act.mailto_url && (
                <a
                  href={act.mailto_url}
                  className="rounded-lg border border-cyan-500/35 bg-cyan-500/15 px-2 py-1 text-[10px] font-semibold text-cyan-100 transition hover:bg-cyan-500/25"
                >
                  Open Mail
                </a>
              )}
              {act.whatsapp_url && (
                <a
                  href={act.whatsapp_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="rounded-lg border border-emerald-500/35 bg-emerald-500/15 px-2 py-1 text-[10px] font-semibold text-emerald-100 transition hover:bg-emerald-500/25"
                >
                  Open WhatsApp
                </a>
              )}
              {act.ics_content && (
                <button
                  type="button"
                  onClick={() => downloadCoworkIcs(act)}
                  className="rounded-lg border border-amber-500/35 bg-amber-500/15 px-2 py-1 text-[10px] font-semibold text-amber-100 transition hover:bg-amber-500/25"
                >
                  Download .ics
                </button>
              )}
              <button
                type="button"
                onClick={() => onCopyAction(act.id, copyText)}
                className="rounded-lg border border-sky-200/[0.24] bg-white/[0.05] px-2 py-1 text-[10px] font-medium text-zinc-200 transition hover:bg-white/[0.1]"
              >
                {copiedActionId === act.id ? "Copied!" : "Copy"}
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
}
