"use client";

import { ClonedVoiceItem, CoworkManifestResponse } from "@/lib/api";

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
              ? "border-violet-500/50 bg-violet-500/20 text-white"
              : "border-white/[0.08] bg-[#0a0b10] text-zinc-400 hover:text-zinc-200"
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
                  : "border-white/[0.08] bg-[#0a0b10] text-zinc-300"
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
          className="min-w-[140px] flex-1 rounded-lg border border-white/[0.1] bg-[#0a0b10] px-2.5 py-1.5 text-[11px] text-zinc-100 placeholder:text-zinc-500 focus:border-fuchsia-500 focus:outline-none"
        />
        <label className="cursor-pointer rounded-lg border border-white/[0.12] bg-white/[0.04] px-2.5 py-1.5 text-[11px] font-medium text-zinc-200 transition hover:bg-white/[0.09]">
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

export interface StudioCoworkCardProps {
  mcpUrl: string;
  coworkManifest: CoworkManifestResponse | null;
  coworkTesting: boolean;
  coworkSummary: string | null;
  coworkCopiedUrl: boolean;
  coworkCopiedPrompt: boolean;
  onCopyUrl: () => void;
  onCopyPrompt: () => void;
  onTestTool: () => void;
}

export function StudioCoworkCard({
  mcpUrl,
  coworkManifest,
  coworkTesting,
  coworkSummary,
  coworkCopiedUrl,
  coworkCopiedPrompt,
  onCopyUrl,
  onCopyPrompt,
  onTestTool,
}: StudioCoworkCardProps) {
  return (
    <section
      aria-label="Sarvam Cowork Remote MCP"
      className="mt-4 rounded-2xl border border-cyan-500/25 bg-gradient-to-br from-[#0e1520]/90 to-[#11121a]/90 p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold text-white">
            Sarvam Cowork (Remote MCP){" "}
            <span className="ml-1.5 rounded-full border border-cyan-500/35 bg-cyan-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-cyan-200">
              JSON-RPC 2.0
            </span>
          </h2>
          <p className="mt-1 text-xs text-zinc-400">
            Connect any MCP client to{" "}
            <span className="font-mono text-zinc-200">{mcpUrl}</span> for{" "}
            <span className="text-zinc-300">
              {coworkManifest?.tools?.length ?? 4} live tools
            </span>{" "}
            (mastery, latest debrief, follow-up recap, and next drill).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onCopyUrl}
            className="rounded-xl border border-white/[0.12] bg-white/[0.05] px-3 py-2 text-xs font-medium text-zinc-200 transition hover:bg-white/[0.1]"
          >
            {coworkCopiedUrl ? "MCP URL Copied!" : "Copy MCP URL"}
          </button>
          <button
            type="button"
            onClick={onCopyPrompt}
            className="rounded-xl border border-white/[0.12] bg-white/[0.05] px-3 py-2 text-xs font-medium text-zinc-200 transition hover:bg-white/[0.1]"
          >
            {coworkCopiedPrompt ? "Prompt Copied!" : "Copy Cowork Prompt"}
          </button>
          <button
            type="button"
            disabled={coworkTesting}
            onClick={onTestTool}
            className="rounded-xl border border-cyan-500/40 bg-cyan-500/20 px-3.5 py-2 text-xs font-semibold text-cyan-100 transition hover:bg-cyan-500/30 disabled:opacity-40"
          >
            {coworkTesting ? "Calling MCP..." : "Test MCP Tool (get_skill_mastery)"}
          </button>
        </div>
      </div>
      {coworkSummary && (
        <p className="mt-3 rounded-xl border border-cyan-500/25 bg-[#0a0b10]/90 px-3.5 py-2.5 font-mono text-xs text-cyan-100">
          {coworkSummary}
        </p>
      )}
    </section>
  );
}
