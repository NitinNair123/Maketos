"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  API_BASE,
  ClonedVoiceItem,
  CoworkManifestResponse,
  LanguageKey,
  OnboardingQuestion,
  ProductPlaybook,
  SystemStatus,
  apiFetch,
  callCoworkMcpTool,
  createClonedVoice,
  createCustomProduct,
  deleteClonedVoice,
  extractApiError,
  fetchClonedVoices,
  fetchCoworkManifest,
  fetchProducts,
  fetchSystemStatus,
  finalizeGuidedProduct,
  generateOnboardingQuestions,
  logoutUser,
  parseProductDocument,
  requestVoiceCoachBriefing,
  updateConsent,
} from "@/lib/api";

const ALL_STUDIO_LANGUAGES: Array<{ code: LanguageKey; label: string; native?: string }> = [
  { code: "hinglish", label: "Hinglish" },
  { code: "english", label: "English" },
  { code: "hindi", label: "Hindi", native: "हिन्दी" },
  { code: "tamil", label: "Tamil", native: "தமிழ்" },
  { code: "telugu", label: "Telugu", native: "తెలుగు" },
  { code: "kannada", label: "Kannada", native: "ಕನ್ನಡ" },
  { code: "bengali", label: "Bengali", native: "বাংলা" },
  { code: "marathi", label: "Marathi", native: "मराठी" },
  { code: "gujarati", label: "Gujarati", native: "ગુજરાતી" },
  { code: "malayalam", label: "Malayalam", native: "മലയാളം" },
  { code: "punjabi", label: "Punjabi", native: "ਪੰਜਾਬੀ" },
  { code: "odia", label: "Odia", native: "ଓଡ଼ିଆ" },
];

function creditTone(used: number, limit: number): string {
  if (limit <= 0) return "text-zinc-200";
  const ratio = used / limit;
  if (ratio >= 1) return "text-rose-300";
  if (ratio >= 0.8) return "text-amber-300";
  return "text-zinc-200";
}

type LaunchCallOptions = {
  archetypeOverride?: string | null;
  difficultyOverride?: "easy" | "medium" | "hard";
  voiceStrategyOverride?: string;
};

export default function HomePage() {
  const router = useRouter();
  const customModalTitleId = useId();
  const consentModalTitleId = useId();
  const customDialogRef = useRef<HTMLDialogElement>(null);
  const consentDialogRef = useRef<HTMLDialogElement>(null);
  const launchingRef = useRef<boolean>(false);
  const userPickedVoiceRef = useRef<boolean>(false);
  const pendingLaunchOptsRef = useRef<LaunchCallOptions | null>(null);

  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [products, setProducts] = useState<ProductPlaybook[]>([]);
  const [loadingInitial, setLoadingInitial] = useState<boolean>(true);
  const [selectedProductId, setSelectedProductId] = useState<string>("");
  const [languageStyle, setLanguageStyle] = useState<LanguageKey>("hinglish");
  const [difficulty, setDifficulty] = useState<"easy" | "medium" | "hard">("medium");
  const [selectedArchetype, setSelectedArchetype] = useState<string>("");
  const [leadInfoLevel, setLeadInfoLevel] = useState<"minimal" | "basic" | "detailed">("basic");
  const [voiceStrategy, setVoiceStrategy] = useState<string>("silent_dev");
  const [ttsMode, setTtsMode] = useState<"quality" | "fast">("fast");
  const [recommendedArchetype, setRecommendedArchetype] = useState<string | null>(null);
  const [launching, setLaunching] = useState(false);
  const [coachBriefingLoading, setCoachBriefingLoading] = useState(false);
  const [coachBriefingScript, setCoachBriefingScript] = useState<string | null>(null);
  const [savingConsent, setSavingConsent] = useState(false);
  const [consentError, setConsentError] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Content Studio — Custom Cloned Voices state
  const [clonedVoices, setClonedVoices] = useState<ClonedVoiceItem[]>([]);
  const [selectedCustomVoiceId, setSelectedCustomVoiceId] = useState<string>("");
  const [voiceCloneName, setVoiceCloneName] = useState<string>("");
  const [voiceCloneFile, setVoiceCloneFile] = useState<File | null>(null);
  const [cloningVoice, setCloningVoice] = useState<boolean>(false);
  const [deletingVoiceId, setDeletingVoiceId] = useState<string | null>(null);
  const [voiceCloneError, setVoiceCloneError] = useState<string | null>(null);
  const [voiceCloneStatus, setVoiceCloneStatus] = useState<string | null>(null);

  // Sarvam Cowork (Remote MCP) state
  const [coworkManifest, setCoworkManifest] = useState<CoworkManifestResponse | null>(null);
  const [coworkTesting, setCoworkTesting] = useState<boolean>(false);
  const [coworkSummary, setCoworkSummary] = useState<string | null>(null);
  const [coworkCopiedUrl, setCoworkCopiedUrl] = useState<boolean>(false);
  const [coworkCopiedPrompt, setCoworkCopiedPrompt] = useState<boolean>(false);

  // Quick Custom Product & AI Guided Onboarding modal state
  const [modalTab, setModalTab] = useState<"quick" | "guided">("quick");
  const [customName, setCustomName] = useState("");
  const [customCategory, setCustomCategory] = useState("");
  const [customPrice, setCustomPrice] = useState("");
  const [customDesc, setCustomDesc] = useState("");
  const [customUsp, setCustomUsp] = useState("");
  const [customCompName, setCustomCompName] = useState("");
  const [customCompPrice, setCustomCompPrice] = useState("");
  const [creatingProduct, setCreatingProduct] = useState(false);
  const [customError, setCustomError] = useState<string | null>(null);
  const [parsingDoc, setParsingDoc] = useState(false);
  const [docParseStatus, setDocParseStatus] = useState<string | null>(null);

  const handleDocumentImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setParsingDoc(true);
    setDocParseStatus(null);
    setCustomError(null);
    try {
      const res = await parseProductDocument(file);
      const sp = res.suggested_product;
      if (sp.name) setCustomName(sp.name);
      if (sp.category) setCustomCategory(sp.category);
      if (sp.selling_price > 0) setCustomPrice(String(Math.round(sp.selling_price)));
      if (sp.short_description) setCustomDesc(sp.short_description);
      if (sp.key_usp_or_proof) setCustomUsp(sp.key_usp_or_proof);
      if (sp.main_competitor_name) setCustomCompName(sp.main_competitor_name);
      if (sp.main_competitor_price && sp.main_competitor_price > 0) {
        setCustomCompPrice(String(Math.round(sp.main_competitor_price)));
      }
      setDocParseStatus(
        res.provider === "sarvam_doc_ai"
          ? `Extracted from "${res.filename}" via Sarvam Document AI`
          : `Imported from "${res.filename}" (local text fallback)`
      );
    } catch (err) {
      setCustomError(err instanceof Error ? err.message : "Could not parse uploaded document.");
    } finally {
      setParsingDoc(false);
      e.target.value = "";
    }
  };

  // Guided onboarding step 2 state
  const [guidedStep, setGuidedStep] = useState<1 | 2>(1);
  const [guidedQuestions, setGuidedQuestions] = useState<OnboardingQuestion[]>([]);
  const [guidedAnswers, setGuidedAnswers] = useState<Record<string, string>>({});
  const [guidedIsFallback, setGuidedIsFallback] = useState<boolean>(false);
  const [loadingQuestions, setLoadingQuestions] = useState<boolean>(false);

  const loadBootstrap = useCallback(async () => {
    setLoadingInitial(true);
    setErrorMsg(null);
    try {
      const sys = await fetchSystemStatus();
      const prods = await fetchProducts();
      setStatus(sys);
      setProducts(prods);
      setSelectedProductId((prev) => (prev && prods.some((p) => p.id === prev) ? prev : prods[0]?.id || ""));
      void fetchClonedVoices()
        .then((res) => setClonedVoices(Array.isArray(res?.voices) ? res.voices : []))
        .catch(() => {});
      void fetchCoworkManifest()
        .then((m) => setCoworkManifest(m))
        .catch(() => {});

      const defaultStrat = sys.providers_configured.default_voice_strategy;
      const elevenAvailable =
        sys.providers_configured.elevenlabs_voice &&
        sys.credits_meter.elevenlabs_chars_used < sys.credits_meter.elevenlabs_chars_limit;
      const sarvamAvailable =
        sys.providers_configured.sarvam_voice &&
        sys.credits_meter.sarvam_chars_used < sys.credits_meter.sarvam_chars_limit;

      if (!userPickedVoiceRef.current) {
        if (defaultStrat === "silent_dev") {
          setVoiceStrategy("silent_dev");
        } else if (sarvamAvailable) {
          setVoiceStrategy("sarvam");
        } else if (elevenAvailable) {
          setVoiceStrategy("elevenlabs");
        } else {
          setVoiceStrategy("silent_dev");
        }
      }
    } catch (err) {
      const statusCode = (err as { status?: number })?.status;
      if (statusCode === 401) {
        router.replace("/login");
        return;
      }
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Backend unreachable on port 8000. Start the FastAPI server and retry."
      );
    } finally {
      setLoadingInitial(false);
    }
  }, [router]);

  useEffect(() => {
    void loadBootstrap();
  }, [loadBootstrap]);

  useEffect(() => {
    try {
      const saved = localStorage.getItem("pitchcraft_tts_mode");
      if (saved === "fast" || saved === "quality") {
        setTtsMode(saved);
      }
      const params = new URLSearchParams(window.location.search);
      const drillArch = params.get("drill_archetype");
      if (drillArch) {
        setSelectedArchetype(drillArch);
      }
      const drillDiff = params.get("drill_difficulty");
      if (drillDiff === "easy" || drillDiff === "medium" || drillDiff === "hard") {
        setDifficulty(drillDiff);
      }
    } catch {
      // ignore storage or URL parse errors
    }
  }, []);

  const updateTtsMode = useCallback((mode: "quality" | "fast") => {
    setTtsMode(mode);
    try {
      localStorage.setItem("pitchcraft_tts_mode", mode);
    } catch {
      // ignore storage errors
    }
  }, []);

  const selectedProduct = products.find((p) => p.id === selectedProductId);

  async function launchCallConfirmed(opts?: LaunchCallOptions) {
    if (!selectedProductId || launchingRef.current) return;
    launchingRef.current = true;
    setLaunching(true);
    setErrorMsg(null);
    const resolvedVoice = opts?.voiceStrategyOverride ?? voiceStrategy;
    const resolvedDifficulty = opts?.difficultyOverride ?? difficulty;
    const resolvedArchetype =
      opts?.archetypeOverride !== undefined
        ? opts.archetypeOverride || undefined
        : selectedArchetype || recommendedArchetype || undefined;
    try {
      const res = await apiFetch(`${API_BASE}/api/sessions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          product_id: selectedProductId,
          difficulty: resolvedDifficulty,
          language_style: languageStyle,
          lead_info_level: leadInfoLevel,
          voice_strategy: resolvedVoice,
          tts_mode: ttsMode,
          archetype_override: resolvedArchetype,
          custom_voice_id: selectedCustomVoiceId || null,
        }),
      });
      if (res.status === 401) {
        router.replace("/login");
        return;
      }
      if (!res.ok) {
        throw new Error(await extractApiError(res, "Failed to start simulation session"));
      }
      const data = await res.json();
      try {
        sessionStorage.setItem(`session_boot_${data.session_id}`, JSON.stringify(data));
      } catch {
        // Ignore storage quota errors; call page cleanly hydrates from GET /api/sessions/{id}
      }
      router.push(`/call/${data.session_id}`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not launch session");
      launchingRef.current = false;
      setLaunching(false);
    }
  }

  function handleStartClick(opts?: LaunchCallOptions) {
    if (launchingRef.current || !selectedProductId) return;
    const effectiveVoice = opts?.voiceStrategyOverride ?? voiceStrategy;
    if (!status?.learner.voice_recording_consent && effectiveVoice !== "silent_dev") {
      pendingLaunchOptsRef.current = opts ?? null;
      setConsentError(null);
      consentDialogRef.current?.showModal();
      return;
    }
    void launchCallConfirmed(opts);
  }

  async function handleAcceptConsent() {
    if (savingConsent || launchingRef.current) return;
    setSavingConsent(true);
    setConsentError(null);
    const pendingOpts = pendingLaunchOptsRef.current;
    try {
      await updateConsent(true);
      setStatus((prev) =>
        prev ? { ...prev, learner: { ...prev.learner, voice_recording_consent: true } } : prev
      );
      if (consentDialogRef.current) {
        consentDialogRef.current.returnValue = "";
        consentDialogRef.current.close();
      }
      pendingLaunchOptsRef.current = null;
      setSavingConsent(false);
      await launchCallConfirmed(pendingOpts ?? undefined);
    } catch (err) {
      setConsentError(err instanceof Error ? err.message : "Could not save consent. Please retry.");
      setSavingConsent(false);
    }
  }

  async function handleCreateProduct(e: React.FormEvent) {
    e.preventDefault();
    if (creatingProduct) return;

    const trimmedName = customName.trim();
    const trimmedCategory = customCategory.trim() || "Custom Product";
    const trimmedDesc = customDesc.trim();
    const trimmedUsp = customUsp.trim();
    const trimmedCompName = customCompName.trim() || "Cheaper Market Alternative";
    const parsedPrice = Number(customPrice);
    const parsedCompPrice = customCompPrice.trim() ? Number(customCompPrice) : undefined;

    if (trimmedName.length < 2) {
      setCustomError("Product name must be at least 2 characters.");
      return;
    }
    if (!Number.isFinite(parsedPrice) || parsedPrice <= 0) {
      setCustomError("Selling price must be a positive number.");
      return;
    }
    if (trimmedDesc.length < 8) {
      setCustomError("Description must be at least 8 characters so the AI prospect understands your pitch.");
      return;
    }
    if (parsedCompPrice !== undefined && (!Number.isFinite(parsedCompPrice) || parsedCompPrice < 0)) {
      setCustomError("Competitor price must be 0 or higher.");
      return;
    }

    setCreatingProduct(true);
    setCustomError(null);
    try {
      const created = await createCustomProduct({
        name: trimmedName,
        category: trimmedCategory,
        selling_price: parsedPrice,
        short_description: trimmedDesc,
        target_buyer_summary: "Prospective buyer comparing value, trust, and pricing alternatives",
        key_usp_or_proof: trimmedUsp,
        main_competitor_name: trimmedCompName,
        main_competitor_price: parsedCompPrice && parsedCompPrice > 0 ? parsedCompPrice : undefined,
      });
      const updated = await fetchProducts();
      setProducts(updated);
      setSelectedProductId(created.id);
      setCustomName("");
      setCustomCategory("");
      setCustomPrice("");
      setCustomDesc("");
      setCustomUsp("");
      setCustomCompName("");
      setCustomCompPrice("");
      setCustomError(null);
      if (customDialogRef.current) {
        customDialogRef.current.returnValue = "";
        customDialogRef.current.close();
      }
    } catch (err) {
      setCustomError(err instanceof Error ? err.message : "Failed to save product");
    } finally {
      setCreatingProduct(false);
    }
  }

  function resetProductModalForm() {
    setCustomName("");
    setCustomCategory("");
    setCustomPrice("");
    setCustomDesc("");
    setCustomUsp("");
    setCustomCompName("");
    setCustomCompPrice("");
    setGuidedStep(1);
    setGuidedQuestions([]);
    setGuidedAnswers({});
    setGuidedIsFallback(false);
    setCustomError(null);
  }

  async function handleGenerateGuidedQuestions(e: React.FormEvent) {
    e.preventDefault();
    if (loadingQuestions) return;

    const trimmedName = customName.trim();
    const trimmedCategory = customCategory.trim() || "Custom Product";
    const trimmedDesc = customDesc.trim();
    const parsedPrice = Number(customPrice);

    if (trimmedName.length < 2) {
      setCustomError("Product name must be at least 2 characters.");
      return;
    }
    if (!Number.isFinite(parsedPrice) || parsedPrice <= 0) {
      setCustomError("Selling price must be a positive number.");
      return;
    }
    if (trimmedDesc.length < 8) {
      setCustomError("Description must be at least 8 characters so we can tailor follow-up questions.");
      return;
    }

    setLoadingQuestions(true);
    setCustomError(null);
    try {
      const res = await generateOnboardingQuestions({
        name: trimmedName,
        category: trimmedCategory,
        selling_price: parsedPrice,
        short_description: trimmedDesc,
      });
      setGuidedQuestions(res.questions || []);
      setGuidedIsFallback(Boolean(res.is_fallback));
      const initAnswers: Record<string, string> = {};
      for (const q of res.questions || []) {
        initAnswers[q.id] = "";
      }
      setGuidedAnswers(initAnswers);
      setGuidedStep(2);
    } catch (err) {
      setCustomError(err instanceof Error ? err.message : "Could not generate guided questions");
    } finally {
      setLoadingQuestions(false);
    }
  }

  async function handleFinalizeGuidedProduct(e: React.FormEvent) {
    e.preventDefault();
    if (creatingProduct) return;

    const trimmedName = customName.trim();
    const trimmedCategory = customCategory.trim() || "Custom Product";
    const trimmedDesc = customDesc.trim();
    const parsedPrice = Number(customPrice);

    setCreatingProduct(true);
    setCustomError(null);
    try {
      const created = await finalizeGuidedProduct({
        name: trimmedName,
        category: trimmedCategory,
        selling_price: parsedPrice,
        short_description: trimmedDesc,
        answers: guidedQuestions.map((q) => ({
          id: q.id,
          question: q.question,
          answer: (guidedAnswers[q.id] || "").trim(),
        })),
      });
      const updated = await fetchProducts();
      setProducts(updated);
      setSelectedProductId(created.id);
      resetProductModalForm();
      if (customDialogRef.current) {
        customDialogRef.current.returnValue = "";
        customDialogRef.current.close();
      }
    } catch (err) {
      setCustomError(err instanceof Error ? err.message : "Failed to build product playbook");
    } finally {
      setCreatingProduct(false);
    }
  }

  const activeLlm = status
    ? status.providers_configured.llm_primary_provider === "sarvam" &&
      status.providers_configured.sarvam_llm
      ? "Sarvam 105B"
      : status.providers_configured.groq_llm_and_whisper
      ? "Groq Llama"
      : status.providers_configured.gemini_llm
      ? "Gemini 2.5 Flash"
      : "Offline Dev"
    : loadingInitial
    ? "Connecting..."
    : "Offline";

  const elevenRemaining = status
    ? Math.max(0, status.credits_meter.elevenlabs_chars_limit - status.credits_meter.elevenlabs_chars_used)
    : null;
  const sarvamRemaining = status
    ? Math.max(0, status.credits_meter.sarvam_chars_limit - status.credits_meter.sarvam_chars_used)
    : null;

  async function handlePlayCoachBriefing() {
    setCoachBriefingLoading(true);
    try {
      const res = await requestVoiceCoachBriefing({
        language_code: languageStyle,
        silent_dev: voiceStrategy === "silent_dev",
        tts_mode: ttsMode,
      });
      setCoachBriefingScript(res.coach_script);
      setStatus((prev) =>
        prev
          ? {
              ...prev,
              sarvam_telemetry: prev.sarvam_telemetry
                ? {
                    ...prev.sarvam_telemetry,
                    voice_agent_events: (prev.sarvam_telemetry.voice_agent_events || 0) + 1,
                  }
                : prev.sarvam_telemetry,
            }
          : prev
      );
      if (res.audio_base64 && !res.use_browser_speech_fallback) {
        const audio = new Audio(`data:${res.audio_mime_type || "audio/wav"};base64,${res.audio_base64}`);
        await audio.play().catch(() => {});
      } else if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(res.coach_script);
        utter.lang = languageStyle === "english" ? "en-IN" : "hi-IN";
        window.speechSynthesis.speak(utter);
      }
    } catch (err) {
      setCoachBriefingScript(
        err instanceof Error ? err.message : "Could not play voice coach briefing."
      );
    } finally {
      setCoachBriefingLoading(false);
    }
  }

  async function handleCloneVoice() {
    if (!voiceCloneFile || !voiceCloneName.trim() || cloningVoice) return;
    setCloningVoice(true);
    setVoiceCloneError(null);
    setVoiceCloneStatus(null);
    try {
      const created = await createClonedVoice(voiceCloneFile, voiceCloneName.trim());
      if (created.ok === false) {
        setVoiceCloneError(
          created.message || "Voice cloning is unavailable right now (check API key or try again)."
        );
        return;
      }
      const newVoice: ClonedVoiceItem | null =
        created.voice ||
        (created.voice_id
          ? {
              voice_id: created.voice_id,
              name: created.name || voiceCloneName.trim(),
              description: created.description,
              created_at: created.created_at,
              provider: created.provider,
            }
          : null);
      if (newVoice?.voice_id) {
        setClonedVoices((prev) => [newVoice, ...prev.filter((v) => v.voice_id !== newVoice.voice_id)]);
        setSelectedCustomVoiceId(newVoice.voice_id);
        setVoiceCloneStatus(`Cloned "${newVoice.name || voiceCloneName.trim()}" (${newVoice.voice_id})`);
      } else {
        const refreshed = await fetchClonedVoices();
        setClonedVoices(refreshed.voices || []);
        setVoiceCloneStatus(`Saved voice "${voiceCloneName.trim()}"`);
      }
      setVoiceCloneName("");
      setVoiceCloneFile(null);
      setStatus((prev) =>
        prev?.sarvam_telemetry
          ? {
              ...prev,
              sarvam_telemetry: {
                ...prev.sarvam_telemetry,
                content_studio_ops: (prev.sarvam_telemetry.content_studio_ops || 0) + 1,
              },
            }
          : prev
      );
    } catch (err) {
      setVoiceCloneError(err instanceof Error ? err.message : "Could not clone voice.");
    } finally {
      setCloningVoice(false);
    }
  }

  async function handleDeleteClonedVoice(voiceId: string) {
    if (deletingVoiceId) return;
    setDeletingVoiceId(voiceId);
    setVoiceCloneError(null);
    try {
      const delRes = await deleteClonedVoice(voiceId);
      if (delRes?.ok === false) {
        setVoiceCloneError(delRes.message || "Could not delete cloned voice.");
        return;
      }
      setClonedVoices((prev) => prev.filter((v) => v.voice_id !== voiceId));
      if (selectedCustomVoiceId === voiceId) setSelectedCustomVoiceId("");
      setStatus((prev) =>
        prev?.sarvam_telemetry
          ? {
              ...prev,
              sarvam_telemetry: {
                ...prev.sarvam_telemetry,
                content_studio_ops: (prev.sarvam_telemetry.content_studio_ops || 0) + 1,
              },
            }
          : prev
      );
    } catch (err) {
      setVoiceCloneError(err instanceof Error ? err.message : "Could not delete cloned voice.");
    } finally {
      setDeletingVoiceId(null);
    }
  }

  function resolveCoworkMcpUrl(): string {
    if (coworkManifest?.mcp_url) return coworkManifest.mcp_url;
    const base = API_BASE || (typeof window !== "undefined" ? window.location.origin : "");
    return `${base}/api/cowork/mcp`;
  }

  async function handleCopyCoworkUrl() {
    try {
      await navigator.clipboard.writeText(resolveCoworkMcpUrl());
      setCoworkCopiedUrl(true);
      setTimeout(() => setCoworkCopiedUrl(false), 1800);
    } catch {
      setCoworkSummary("Clipboard blocked — copy MCP URL manually.");
    }
  }

  async function handleCopyCoworkPrompt() {
    const firstPrompt =
      coworkManifest?.prompts?.[0]?.prompt ||
      coworkManifest?.sample_prompts?.[0]?.prompt ||
      `Connect to the PitchCraft Remote MCP server at ${resolveCoworkMcpUrl()}. Call get_skill_mastery and recommend_next_drill, then brief me on my weakest sales skill and today's practice drill.`;
    try {
      await navigator.clipboard.writeText(firstPrompt);
      setCoworkCopiedPrompt(true);
      setTimeout(() => setCoworkCopiedPrompt(false), 1800);
    } catch {
      setCoworkSummary("Clipboard blocked — copy prompt manually.");
    }
  }

  async function handleTestCoworkTool() {
    if (coworkTesting) return;
    setCoworkTesting(true);
    try {
      const res = await callCoworkMcpTool("get_skill_mastery");
      if (res.error) {
        setCoworkSummary(`MCP Error (${res.error.code}): ${res.error.message}`);
      } else {
        const structured = res.result?.structuredContent;
        const textBlock = res.result?.content?.[0]?.text;
        if (structured) {
          const mastery = structured.overall_mastery ?? "—";
          const level = structured.level_title ?? "Sales Rep";
          const streak = structured.practice_streak_days ?? 0;
          const rawWeakest = structured.weakest_skill as
            | string
            | { key?: string; label?: string; score?: number }
            | null
            | undefined;
          const weakest = rawWeakest
            ? typeof rawWeakest === "string"
              ? rawWeakest
              : rawWeakest.label
              ? `${rawWeakest.label} (${rawWeakest.score ?? 0})`
              : rawWeakest.key || null
            : null;
          setCoworkSummary(
            `Mastery: ${mastery}/100 (${level}) · Streak: ${streak}d${weakest ? ` · Weakest: ${weakest}` : ""}`
          );
        } else {
          setCoworkSummary(textBlock || "MCP tool get_skill_mastery responded OK.");
        }
      }
      setStatus((prev) =>
        prev?.sarvam_telemetry
          ? {
              ...prev,
              sarvam_telemetry: {
                ...prev.sarvam_telemetry,
                cowork_mcp_calls: (prev.sarvam_telemetry.cowork_mcp_calls || 0) + 1,
              },
            }
          : prev
      );
    } catch (err) {
      setCoworkSummary(err instanceof Error ? err.message : "Could not call Cowork MCP tool.");
    } finally {
      setCoworkTesting(false);
    }
  }

  return (
    <div className="min-h-screen">
      {/* Top Studio Navbar */}
      <nav className="sticky top-0 z-20 border-b border-white/[0.06] bg-[#090a0f]/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-5 py-3.5">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-violet-500 to-indigo-600 shadow-lg shadow-violet-600/25">
              <svg className="h-4.5 w-4.5 text-white" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true">
                <path d="M4 12v0M8 8v8M12 4v16M16 7v10M20 12v0" />
              </svg>
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-bold tracking-tight text-white">PitchCraft</span>
                <span className="rounded-md border border-violet-500/30 bg-violet-500/10 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-violet-300">
                  Voice AI
                </span>
              </div>
              <p className="text-[11px] text-zinc-400">Live Customer Psychology Simulator</p>
            </div>
          </div>

          {status ? (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="flex items-center gap-1.5 rounded-full border border-white/[0.08] bg-white/[0.03] px-2.5 py-1 text-zinc-300">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                {activeLlm}
              </span>
              <span
                title={status.credits_meter.elevenlabs_license_note}
                className="rounded-full border border-white/[0.08] bg-white/[0.03] px-2.5 py-1 font-mono text-zinc-400"
              >
                11Labs{" "}
                <strong
                  className={creditTone(
                    status.credits_meter.elevenlabs_chars_used,
                    status.credits_meter.elevenlabs_chars_limit
                  )}
                >
                  {status.credits_meter.elevenlabs_chars_used.toLocaleString()}
                </strong>
                /{(status.credits_meter.elevenlabs_chars_limit / 1000).toFixed(0)}k
              </span>
              <span className="rounded-full border border-white/[0.08] bg-white/[0.03] px-2.5 py-1 font-mono text-zinc-400">
                Sarvam{" "}
                <strong
                  className={creditTone(
                    status.credits_meter.sarvam_chars_used,
                    status.credits_meter.sarvam_chars_limit
                  )}
                >
                  {status.credits_meter.sarvam_chars_used.toLocaleString()}
                </strong>
                /{(status.credits_meter.sarvam_chars_limit / 1000).toFixed(0)}k
              </span>
              <span className="hidden rounded-full border border-white/[0.08] bg-white/[0.03] px-2.5 py-1 font-mono text-zinc-400 sm:inline-flex">
                Turns{" "}
                <strong
                  className={`ml-1 ${creditTone(
                    status.credits_meter.llm_turns_used,
                    status.credits_meter.daily_llm_turn_limit
                  )}`}
                >
                  {status.credits_meter.llm_turns_used}
                </strong>
                /{status.credits_meter.daily_llm_turn_limit}
              </span>
              <span
                className={`rounded-full border px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider ${
                  status.learner.access_tier === "full"
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                    : "border-amber-500/30 bg-amber-500/10 text-amber-300"
                }`}
              >
                {status.learner.access_tier === "full" ? "Admin · Full API" : "Limited Access"}
              </span>
              {status.account?.permissions.can_access_admin && (
                <Link
                  href="/admin"
                  className="rounded-full border border-white/[0.12] bg-white/[0.04] px-2.5 py-1 text-zinc-200 transition hover:bg-white/[0.09]"
                >
                  Admin
                </Link>
              )}
              <button
                type="button"
                onClick={() => {
                  void logoutUser().then(() => router.replace("/login"));
                }}
                className="rounded-full border border-white/[0.12] bg-white/[0.04] px-2.5 py-1 text-zinc-300 transition hover:bg-white/[0.09] hover:text-white"
              >
                Sign out
              </button>
            </div>
          ) : (
            <span className="flex items-center gap-1.5 rounded-full border border-white/[0.08] bg-white/[0.03] px-3 py-1 text-[11px] text-zinc-400">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  loadingInitial ? "animate-pulse bg-amber-400" : "bg-rose-400"
                }`}
              />
              {activeLlm}
            </span>
          )}
        </div>
      </nav>

      <main className="mx-auto max-w-6xl px-5 py-8 sm:py-10">
        {/* Hero */}
        <section className="animate-fade-up mb-7 max-w-3xl">
          <div className="mb-3 flex flex-wrap items-center gap-2 text-[11px]">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-violet-500/35 bg-violet-500/12 px-3 py-1 font-semibold text-violet-200">
              <span className="h-1.5 w-1.5 rounded-full bg-violet-400" />
              Powered by Sarvam AI
            </span>
            <span className="rounded-full border border-white/[0.08] bg-white/[0.03] px-2.5 py-1 font-mono text-zinc-300">
              {status?.sarvam_models?.llm || "sarvam-105b"} · {status?.sarvam_models?.stt || "saaras:v4"} · {status?.sarvam_models?.tts_beta_active ? "Sarvam's latest TTS model" : status?.sarvam_models?.tts || "bulbul:v4-flash"} · {status?.sarvam_models?.translate || "mayura:v1"}
            </span>
            <span className="rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-1 text-emerald-300">
              10 Indian Languages + Hinglish &amp; English (12 Modes)
            </span>
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl">
            Practice closing before the real call.
          </h1>
          <p className="mt-2.5 text-sm leading-relaxed text-zinc-400">
            Learn real-world sales &amp; negotiation across 10 Indian languages + Hinglish &amp; English (12 modes) with autonomous AI prospects, hidden budgets, Coach Whisper hints, and native-language coaching debriefs.
          </p>
        </section>

        {/* Skill Mastery & Recommended Next Drill (Learn a New Skill Track) */}
        {status?.skill_summary && (
          <section className="animate-fade-up mb-7 rounded-3xl border border-white/[0.08] bg-gradient-to-br from-[#121420]/95 to-[#0d0e16]/95 p-5 shadow-xl">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wider text-violet-300">
                    Skill Mastery
                  </span>
                  <span className="rounded-full border border-white/[0.1] bg-white/[0.05] px-2.5 py-0.5 text-[11px] font-semibold text-white">
                    {status.skill_summary.level_title} · {status.skill_summary.overall_mastery}/100
                  </span>
                  <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-medium text-amber-300">
                    Streak: {status.skill_summary.practice_streak_days}d · {status.skill_summary.completed_sessions} calls
                  </span>
                </div>
                <p className="text-xs text-zinc-400">
                  <strong className="text-zinc-200">{status.skill_summary.recommended_next_drill.title}:</strong>{" "}
                  {status.skill_summary.recommended_next_drill.goal_tip}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={coachBriefingLoading}
                  onClick={() => void handlePlayCoachBriefing()}
                  className="shrink-0 rounded-xl border border-indigo-500/40 bg-indigo-500/15 px-3 py-2 text-xs font-semibold text-indigo-200 transition hover:bg-indigo-500/25 disabled:opacity-40"
                >
                  {coachBriefingLoading ? "Briefing..." : "Voice Coach Briefing"}
                </button>
                <button
                  type="button"
                  disabled={launching || !selectedProductId}
                  onClick={() => {
                    const drill = status.skill_summary!.recommended_next_drill;
                    setDifficulty(drill.difficulty);
                    setSelectedArchetype(drill.archetype_override);
                    setRecommendedArchetype(drill.archetype_override);
                    handleStartClick({
                      archetypeOverride: drill.archetype_override,
                      difficultyOverride: drill.difficulty,
                    });
                  }}
                  className="shrink-0 rounded-xl border border-violet-500/40 bg-violet-500/15 px-3.5 py-2 text-xs font-semibold text-violet-200 transition hover:bg-violet-500/25 disabled:opacity-40"
                >
                  Practice Recommended Drill →
                </button>
              </div>
            </div>
            {coachBriefingScript && (
              <div className="mt-3 rounded-xl border border-indigo-500/25 bg-indigo-500/[0.08] px-3.5 py-2.5 text-xs text-indigo-100">
                <span className="mr-2 rounded bg-indigo-500/25 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-indigo-200">
                  Samvaad Coach
                </span>
                {coachBriefingScript}
              </div>
            )}
            <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
              {status.skill_summary.skills.map((sk) => (
                <div key={sk.key} className="rounded-xl border border-white/[0.06] bg-[#0a0b10]/80 p-2.5">
                  <div className="flex items-center justify-between gap-1 text-[11px]">
                    <span className="truncate font-medium text-zinc-300">{sk.short_label}</span>
                    <span className="font-mono text-zinc-400">{sk.rated ? sk.score : "—"}</span>
                  </div>
                  <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-violet-500 to-emerald-400 transition-all"
                      style={{ width: `${sk.rated ? Math.max(4, sk.score) : 0}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {errorMsg && (
          <div
            role="alert"
            className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200"
          >
            <span>{errorMsg}</span>
            <div className="flex items-center gap-2">
              {!status && (
                <button
                  type="button"
                  onClick={() => void loadBootstrap()}
                  className="rounded-lg border border-rose-400/40 bg-rose-500/20 px-2.5 py-1 font-semibold text-white transition hover:bg-rose-500/30"
                >
                  Retry Connection
                </button>
              )}
              <button
                type="button"
                onClick={() => setErrorMsg(null)}
                className="text-rose-300 transition hover:text-white"
              >
                Dismiss
              </button>
            </div>
          </div>
        )}

        <div className="grid items-start gap-7 lg:grid-cols-12">
          {/* Left: Product Playbooks */}
          <section className="animate-fade-up space-y-4 lg:col-span-7">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-white/[0.08] font-mono text-[11px] font-semibold text-zinc-300">
                  1
                </span>
                <h2 className="text-sm font-semibold tracking-tight text-zinc-100">Choose Your Pitch</h2>
              </div>
              <button
                type="button"
                onClick={() => {
                  setCustomError(null);
                  customDialogRef.current?.showModal();
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.1] bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-violet-500/50 hover:bg-violet-500/10 hover:text-white active:scale-[0.98]"
              >
                <svg className="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true">
                  <path d="M12 5v14M5 12h14" />
                </svg>
                Add Your Product
              </button>
            </div>

            <div className="space-y-3">
              {loadingInitial ? (
                <div className="space-y-3" aria-busy="true" aria-label="Loading products">
                  {[0, 1].map((idx) => (
                    <div
                      key={idx}
                      className="h-28 animate-pulse rounded-2xl border border-white/[0.06] bg-[#11121a]/80 p-5"
                    />
                  ))}
                </div>
              ) : products.length === 0 ? (
                <div className="rounded-2xl border border-white/[0.07] bg-[#11121a]/80 p-6 text-center text-xs text-zinc-400">
                  <p>No product playbooks loaded yet.</p>
                  <button
                    type="button"
                    onClick={() => void loadBootstrap()}
                    className="mt-3 rounded-xl border border-white/[0.1] bg-white/[0.05] px-3.5 py-2 font-semibold text-zinc-200 transition hover:bg-white/[0.1]"
                  >
                    Reload Playbooks
                  </button>
                </div>
              ) : (
                products.map((prod) => {
                  const active = prod.id === selectedProductId;
                  return (
                    <button
                      key={prod.id}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setSelectedProductId(prod.id)}
                      className={`group relative w-full rounded-2xl border p-5 text-left transition-all duration-200 ${
                        active
                          ? "border-violet-500/60 bg-gradient-to-b from-violet-500/[0.11] to-[#12131c] shadow-[0_0_0_1px_rgba(139,92,246,0.2),0_12px_32px_-12px_rgba(124,58,237,0.35)]"
                          : "border-white/[0.07] bg-[#11121a]/80 hover:border-white/[0.14] hover:bg-[#141620]"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-4">
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-[11px] font-medium uppercase tracking-wider text-violet-300/90">
                              {prod.category}
                            </span>
                            {active && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-violet-500/20 px-2 py-0.5 text-[10px] font-semibold text-violet-200">
                                Selected
                              </span>
                            )}
                          </div>
                          <h3 className="break-words text-base font-semibold text-white">{prod.name}</h3>
                        </div>
                        <span className="shrink-0 rounded-xl border border-emerald-500/20 bg-emerald-500/10 px-3 py-1.5 font-mono text-sm font-semibold text-emerald-300">
                          ₹{prod.selling_price.toLocaleString("en-IN")}
                        </span>
                      </div>
                      <p className="mt-2.5 break-words text-xs leading-relaxed text-zinc-400">
                        {prod.short_description}
                      </p>
                    </button>
                  );
                })
              )}
            </div>

            {selectedProduct &&
              (selectedProduct.verified_facts || selectedProduct.inferred_assumptions) && (() => {
                const vf = selectedProduct.verified_facts || {};
                const verifiedEntries: { label: string; value: string }[] = [];
                const seenValues = new Set<string>();
                for (const [key, val] of Object.entries(vf)) {
                  if (typeof val === "string" && val.trim().length > 0) {
                    const norm = val.trim().toLowerCase();
                    if (!seenValues.has(norm)) {
                      seenValues.add(norm);
                      verifiedEntries.push({ label: key.replace(/_/g, " "), value: val });
                    }
                  }
                }
                const confirmedQa =
                  vf.confirmed_qa && typeof vf.confirmed_qa === "object" && !Array.isArray(vf.confirmed_qa)
                    ? (vf.confirmed_qa as Record<string, unknown>)
                    : null;
                if (confirmedQa) {
                  for (const [qKey, qVal] of Object.entries(confirmedQa)) {
                    if (typeof qVal === "string" && qVal.trim().length > 0) {
                      const norm = qVal.trim().toLowerCase();
                      if (!seenValues.has(norm)) {
                        seenValues.add(norm);
                        verifiedEntries.push({ label: qKey.replace(/_/g, " "), value: qVal });
                      }
                    }
                  }
                }

                const ia = selectedProduct.inferred_assumptions || {};
                const assumptionNotes = Array.isArray(ia.assumptions_notes)
                  ? (ia.assumptions_notes as unknown[]).filter(
                      (item): item is string => typeof item === "string" && item.trim().length > 0
                    )
                  : [];

                if (verifiedEntries.length === 0 && assumptionNotes.length === 0) return null;

                return (
                  <div className="space-y-3 rounded-2xl border border-white/[0.07] bg-[#11121a]/70 p-5">
                    {verifiedEntries.length > 0 && (
                      <div>
                        <div className="mb-3 flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2 text-xs font-semibold text-zinc-200">
                            <svg className="h-4 w-4 text-emerald-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                              <path d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" strokeLinecap="round" strokeLinejoin="round" />
                            </svg>
                            Verified Pitch Facts
                          </div>
                          <span className="rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                            Confirmed
                          </span>
                        </div>
                        <div className="grid gap-2.5 sm:grid-cols-2">
                          {verifiedEntries.map((entry, idx) => (
                            <div
                              key={`${entry.label}-${idx}`}
                              className="rounded-xl border border-emerald-500/15 bg-white/[0.02] p-3 text-xs"
                            >
                              <div className="text-[10px] font-semibold uppercase tracking-wider text-emerald-300/80">
                                {entry.label}
                              </div>
                              <div className="mt-1 break-words leading-relaxed text-zinc-300">
                                {entry.value}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {assumptionNotes.length > 0 && (
                      <div className="border-t border-white/[0.06] pt-3.5">
                        <div className="mb-2.5 flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-amber-200">
                            AI-Inferred Assumptions
                          </span>
                          <span className="rounded-full border border-amber-500/25 bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-300">
                            Unconfirmed · Simulation Defaults
                          </span>
                        </div>
                        <ul className="space-y-1.5 text-xs text-zinc-400">
                          {assumptionNotes.map((note, idx) => (
                            <li
                              key={idx}
                              className="flex items-start gap-2 rounded-xl border border-amber-500/15 bg-amber-500/[0.04] px-3 py-2"
                            >
                              <span className="mt-0.5 text-amber-400">•</span>
                              <span className="break-words leading-relaxed text-zinc-300">{note}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                );
              })()}
          </section>

          {/* Right: Call Setup Studio Card */}
          <section className="animate-fade-up rounded-3xl border border-white/[0.08] bg-[#11121a]/90 p-6 shadow-2xl backdrop-blur-xl lg:sticky lg:top-20 lg:col-span-5">
            <div className="mb-5 flex items-center gap-2">
              <span className="flex h-5 w-5 items-center justify-center rounded-full bg-white/[0.08] font-mono text-[11px] font-semibold text-zinc-300">
                2
              </span>
              <h2 className="text-sm font-semibold tracking-tight text-zinc-100">Call Setup</h2>
            </div>

            <div className="space-y-5">
              {/* Language */}
              <div>
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-zinc-400">Language &amp; Cadence</span>
                  <span className="rounded-full border border-violet-500/30 bg-violet-500/10 px-2 py-0.5 text-[10px] font-semibold text-violet-200">
                    10 Indian Languages + Hinglish &amp; English (12 Modes)
                  </span>
                </div>
                <div
                  role="group"
                  aria-label="Select call language"
                  className="grid grid-cols-3 gap-1.5 rounded-xl border border-white/[0.06] bg-[#0a0b10] p-1.5"
                >
                  {ALL_STUDIO_LANGUAGES.map((lang) => (
                    <button
                      key={lang.code}
                      type="button"
                      aria-pressed={languageStyle === lang.code}
                      onClick={() => setLanguageStyle(lang.code)}
                      className={`rounded-lg px-2 py-1.5 text-left transition-all ${
                        languageStyle === lang.code
                          ? "border border-violet-500/45 bg-violet-500/20 text-white shadow-sm"
                          : "border border-transparent text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200"
                      }`}
                    >
                      <span className="block text-[11px] font-semibold leading-tight">{lang.label}</span>
                      {lang.native && (
                        <span className="block text-[10px] text-zinc-500 leading-tight">{lang.native}</span>
                      )}
                    </button>
                  ))}
                </div>
              </div>

              {/* Difficulty */}
              <div>
                <span className="mb-2 block text-xs font-medium text-zinc-400">Prospect Resistance</span>
                <div className="grid grid-cols-3 gap-1.5 rounded-xl border border-white/[0.06] bg-[#0a0b10] p-1">
                  {(
                    [
                      { id: "easy", label: "Easy", dot: "bg-emerald-400" },
                      { id: "medium", label: "Medium", dot: "bg-amber-400" },
                      { id: "hard", label: "Hard", dot: "bg-rose-400" },
                    ] as const
                  ).map((lvl) => (
                    <button
                      key={lvl.id}
                      type="button"
                      aria-pressed={difficulty === lvl.id}
                      onClick={() => setDifficulty(lvl.id)}
                      className={`flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold transition-all ${
                        difficulty === lvl.id
                          ? "bg-white/[0.1] text-white shadow-sm"
                          : "text-zinc-400 hover:text-zinc-200"
                      }`}
                    >
                      <span className={`h-1.5 w-1.5 rounded-full ${lvl.dot}`} />
                      {lvl.label}
                    </button>
                  ))}
                </div>
                <p className="mt-1.5 text-[11px] text-zinc-400">
                  Medium &amp; Hard add competitor bluffs, stakeholder excuses, and occasional unconvertible leads.
                </p>
              </div>

              {/* Buyer Persona / Archetype */}
              <div>
                <div className="mb-2 flex items-center justify-between gap-2">
                  <label htmlFor="buyer-archetype" className="text-xs font-medium text-zinc-400">
                    Buyer Persona / Archetype
                  </label>
                  <span className="text-[10px] text-zinc-500">
                    {status?.archetypes?.length ? `${status.archetypes.length} calibrated` : "Auto"}
                  </span>
                </div>
                <select
                  id="buyer-archetype"
                  value={selectedArchetype}
                  onChange={(e) => setSelectedArchetype(e.target.value)}
                  className="w-full rounded-xl border border-white/[0.09] bg-[#0a0b10] px-3 py-2 text-xs text-zinc-200 focus:border-violet-500 focus:outline-none"
                >
                  <option value="">Auto (by Difficulty)</option>
                  {(status?.archetypes || []).map((arch) => (
                    <option key={arch.key} value={arch.key}>
                      {arch.label} ({arch.convertibility.replace(/_/g, " ")})
                    </option>
                  ))}
                </select>
                {selectedArchetype && status?.archetypes && (() => {
                  const chosen = status.archetypes.find((a) => a.key === selectedArchetype);
                  if (!chosen) return null;
                  return (
                    <p className="mt-1.5 text-[11px] text-violet-200/90">
                      <strong className="capitalize text-violet-300">
                        {chosen.convertibility.replace(/_/g, " ")}:
                      </strong>{" "}
                      {chosen.summary}
                    </p>
                  );
                })()}
              </div>

              {/* Lead Card Detail */}
              <div>
                <span className="mb-2 block text-xs font-medium text-zinc-400">CRM Lead Info</span>
                <div className="grid grid-cols-3 gap-1.5 rounded-xl border border-white/[0.06] bg-[#0a0b10] p-1">
                  {(["minimal", "basic", "detailed"] as const).map((info) => (
                    <button
                      key={info}
                      type="button"
                      aria-pressed={leadInfoLevel === info}
                      onClick={() => setLeadInfoLevel(info)}
                      className={`rounded-lg px-3 py-2 text-xs font-semibold capitalize transition-all ${
                        leadInfoLevel === info
                          ? "bg-white/[0.1] text-white shadow-sm"
                          : "text-zinc-400 hover:text-zinc-200"
                      }`}
                    >
                      {info}
                    </button>
                  ))}
                </div>
              </div>

              {/* Voice Engine */}
              <div>
                <span className="mb-2 block text-xs font-medium text-zinc-400">AI Voice Engine</span>
                <div className="grid grid-cols-2 gap-2">
                  {[
                    {
                      id: "sarvam",
                      label: "Sarvam AI",
                      sub: !status
                        ? "Bulbul v4 · 12 modes"
                        : !status.providers_configured.sarvam_voice
                        ? "No key · fallback"
                        : sarvamRemaining === 0
                        ? "Cap reached"
                        : "Recommended · 12 modes",
                    },
                    {
                      id: "elevenlabs",
                      label: "ElevenLabs",
                      sub: !status
                        ? "Most expressive"
                        : !status.providers_configured.elevenlabs_voice
                        ? "No key · fallback"
                        : elevenRemaining === 0
                        ? "Cap reached"
                        : "Fallback voice",
                    },
                    { id: "auto", label: "Auto Pin", sub: "Sarvam-first" },
                    { id: "silent_dev", label: "Browser", sub: "0 API credits" },
                  ].map((v) => {
                    const active = voiceStrategy === v.id;
                    return (
                      <button
                        key={v.id}
                        type="button"
                        aria-pressed={active}
                        onClick={() => {
                          userPickedVoiceRef.current = true;
                          setVoiceStrategy(v.id);
                        }}
                        className={`rounded-xl border px-3 py-2.5 text-left transition-all ${
                          active
                            ? "border-violet-500/60 bg-violet-500/15 text-white"
                            : "border-white/[0.07] bg-[#0a0b10]/70 text-zinc-400 hover:border-white/[0.14] hover:text-zinc-200"
                        }`}
                      >
                        <div className="text-xs font-semibold">{v.label}</div>
                        <div className="text-[10px] text-zinc-400">{v.sub}</div>
                      </button>
                    );
                  })}
                </div>
                {voiceStrategy !== "silent_dev" && voiceStrategy !== "elevenlabs" && (
                  <div className="mt-2.5">
                    <span className="mb-1.5 block text-[11px] font-medium text-zinc-400">
                      Voice Speed / Quality
                    </span>
                    <div className="grid grid-cols-2 gap-2">
                      {[
                        { id: "quality" as const, label: "Expressive", sub: "Sarvam's latest TTS model" },
                        { id: "fast" as const, label: "Fast", sub: "Bulbul v4-flash · lower latency" },
                      ].map((m) => {
                        const active = ttsMode === m.id;
                        return (
                          <button
                            key={m.id}
                            type="button"
                            aria-pressed={active}
                            onClick={() => updateTtsMode(m.id)}
                            className={`rounded-xl border px-3 py-2 text-left transition-all ${
                              active
                                ? "border-emerald-500/50 bg-emerald-500/12 text-white"
                                : "border-white/[0.07] bg-[#0a0b10]/70 text-zinc-400 hover:border-white/[0.14] hover:text-zinc-200"
                            }`}
                          >
                            <div className="text-xs font-semibold">{m.label}</div>
                            <div className="text-[10px] text-zinc-400">{m.sub}</div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>

              {/* Content Studio — Custom Buyer Voice */}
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
                    onClick={() => setSelectedCustomVoiceId("")}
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
                          onClick={() => setSelectedCustomVoiceId(v.voice_id)}
                          className="font-medium hover:underline"
                        >
                          {v.name}
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete voice ${v.name}`}
                          disabled={deletingVoiceId === v.voice_id}
                          onClick={() => void handleDeleteClonedVoice(v.voice_id)}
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
                    onChange={(e) => setVoiceCloneName(e.target.value)}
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
                        setVoiceCloneFile(f);
                        setVoiceCloneError(null);
                      }}
                    />
                  </label>
                  <button
                    type="button"
                    disabled={!voiceCloneFile || !voiceCloneName.trim() || cloningVoice}
                    onClick={() => void handleCloneVoice()}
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

              {/* Primary Dial CTA */}
              <button
                type="button"
                disabled={launching || !selectedProductId}
                onClick={() => handleStartClick()}
                className="group relative flex w-full items-center justify-center gap-2.5 overflow-hidden rounded-2xl bg-gradient-to-r from-violet-600 to-indigo-600 px-5 py-3.5 text-sm font-semibold text-white shadow-[0_8px_28px_-6px_rgba(124,58,237,0.65)] transition-all hover:brightness-110 active:scale-[0.98] disabled:opacity-50"
              >
                {launching ? (
                  <>
                    <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />
                    Dialing Prospect...
                  </>
                ) : (
                  <>
                    <svg className="h-4 w-4 transition-transform group-hover:rotate-12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="M22 16.92v3a2 2 0 01-2.18 2 19.79 19.79 0 01-8.63-3.07 19.5 19.5 0 01-6-6 19.79 19.79 0 01-3.07-8.67A2 2 0 014.11 2h3a2 2 0 012 1.72 12.84 12.84 0 00.7 2.81 2 2 0 01-.45 2.11L8.09 9.91a16 16 0 006 6l1.27-1.27a2 2 0 012.11-.45 12.84 12.84 0 002.81.7A2 2 0 0122 16.92z" />
                    </svg>
                    Start Voice Call
                  </>
                )}
              </button>
            </div>
          </section>
        </div>

        {/* Live 11-Product Sarvam AI Stack Strip */}
        <section
          aria-label="Active Sarvam AI products"
          className="mt-6 flex flex-wrap items-center gap-2 rounded-2xl border border-white/[0.07] bg-[#12131c]/80 px-4 py-3 text-[11px]"
        >
          <span className="mr-1 font-semibold uppercase tracking-wider text-violet-300">
            Sarvam AI Stack · 11 Active
          </span>
          {(
            [
              { label: "105B Conversations", count: status?.sarvam_telemetry?.llm_calls, unit: "calls" },
              { label: "Token Factory (glm5.3-flash)", count: status?.sarvam_telemetry?.token_factory_calls, unit: "calls" },
              { label: "Prism System-1", count: status?.sarvam_telemetry?.prism_calls, unit: "calls" },
              { label: "Saaras v4 STT", count: status?.sarvam_telemetry?.stt_requests, unit: "reqs" },
              { label: "Bulbul TTS", count: status?.sarvam_telemetry?.tts_requests, unit: "reqs" },
              { label: "Mayura v1 Translate", count: status?.sarvam_telemetry?.translate_requests, unit: "reqs" },
              { label: "Document AI", count: status?.sarvam_telemetry?.doc_ai_pages, unit: "pgs" },
              { label: "Dictate (v2/dictate)", count: status?.sarvam_telemetry?.dictate_requests, unit: "notes" },
              { label: "Voice Agents (Samvaad)", count: status?.sarvam_telemetry?.voice_agent_events, unit: "events" },
              { label: "Content Studio", count: status?.sarvam_telemetry?.content_studio_ops, unit: "ops" },
              { label: "Cowork MCP", count: status?.sarvam_telemetry?.cowork_mcp_calls, unit: "calls" },
            ] as const
          ).map((item) => (
            <span
              key={item.label}
              className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-0.5 font-medium text-emerald-200"
            >
              <span>{item.label}</span>
              {typeof item.count === "number" && (
                <span className="font-mono text-[10px] text-emerald-300/90">
                  · {item.count} {item.unit}
                </span>
              )}
            </span>
          ))}
        </section>

        {/* Sarvam Cowork (Remote MCP) Card */}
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
                <span className="font-mono text-zinc-200">{resolveCoworkMcpUrl()}</span> for{" "}
                <span className="text-zinc-300">
                  {coworkManifest?.tools?.length ?? 4} live tools
                </span>{" "}
                (mastery, latest debrief, follow-up recap, and next drill).
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void handleCopyCoworkUrl()}
                className="rounded-xl border border-white/[0.12] bg-white/[0.05] px-3 py-2 text-xs font-medium text-zinc-200 transition hover:bg-white/[0.1]"
              >
                {coworkCopiedUrl ? "MCP URL Copied!" : "Copy MCP URL"}
              </button>
              <button
                type="button"
                onClick={() => void handleCopyCoworkPrompt()}
                className="rounded-xl border border-white/[0.12] bg-white/[0.05] px-3 py-2 text-xs font-medium text-zinc-200 transition hover:bg-white/[0.1]"
              >
                {coworkCopiedPrompt ? "Prompt Copied!" : "Copy Cowork Prompt"}
              </button>
              <button
                type="button"
                disabled={coworkTesting}
                onClick={() => void handleTestCoworkTool()}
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
      </main>

      {/* Modal 1: Add Custom Product (Quick Form + AI Guided 3-4 Qs) */}
      <dialog
        ref={customDialogRef}
        aria-labelledby={customModalTitleId}
        onClick={(e) => {
          if (e.target === customDialogRef.current && !creatingProduct && !loadingQuestions) {
            customDialogRef.current.close();
          }
        }}
        onClose={() => {
          if (customDialogRef.current) customDialogRef.current.returnValue = "";
          setCustomError(null);
        }}
        className="m-auto w-[calc(100%-2rem)] max-w-lg rounded-3xl border border-white/[0.1] bg-[#12131c] p-6 text-zinc-100 shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id={customModalTitleId} className="text-lg font-bold text-white">
              Pitch Your Own Product
            </h2>
            <p className="mt-1 text-xs text-zinc-400">
              Add your product manually or answer 3–4 tailored AI questions to separate verified facts from assumptions.
            </p>
          </div>
          <button
            type="button"
            aria-label="Close modal"
            disabled={creatingProduct || loadingQuestions}
            onClick={() => customDialogRef.current?.close()}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-white/[0.08] bg-white/[0.03] text-zinc-400 transition hover:bg-white/[0.08] hover:text-white disabled:opacity-40"
          >
            ✕
          </button>
        </div>

        {/* 2-Tab Mode Switcher */}
        <div
          role="tablist"
          aria-label="Product onboarding mode"
          className="mt-4 grid grid-cols-2 gap-1.5 rounded-xl border border-white/[0.06] bg-[#0a0b10] p-1 text-xs"
        >
          <button
            type="button"
            role="tab"
            aria-selected={modalTab === "quick"}
            disabled={creatingProduct || loadingQuestions}
            onClick={() => {
              setModalTab("quick");
              setCustomError(null);
            }}
            className={`rounded-lg px-3 py-2 font-semibold transition ${
              modalTab === "quick" ? "bg-white/[0.1] text-white shadow-sm" : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            Quick Form
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={modalTab === "guided"}
            disabled={creatingProduct || loadingQuestions}
            onClick={() => {
              setModalTab("guided");
              setCustomError(null);
            }}
            className={`rounded-lg px-3 py-2 font-semibold transition ${
              modalTab === "guided"
                ? "bg-violet-500/25 text-violet-100 shadow-sm"
                : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            AI Guided (3–4 Qs)
          </button>
        </div>

        {customError && (
          <div
            role="alert"
            className="mt-4 rounded-xl border border-rose-500/35 bg-rose-500/15 px-3.5 py-2.5 text-xs text-rose-200"
          >
            {customError}
          </div>
        )}

        {modalTab === "quick" ? (
          <form onSubmit={handleCreateProduct} className="mt-5 space-y-3.5 text-xs">
            <div className="rounded-xl border border-violet-500/25 bg-violet-500/[0.07] p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="font-semibold text-violet-100">
                    Import PDF Brochure / Pricing Sheet
                  </p>
                  <p className="text-[11px] text-zinc-400">
                    Powered by Sarvam Document AI (`doc-ai/v1`) — auto-fills product facts below.
                  </p>
                </div>
                <label className="cursor-pointer rounded-lg border border-violet-400/40 bg-violet-500/20 px-3 py-1.5 text-[11px] font-semibold text-violet-100 transition hover:bg-violet-500/30">
                  {parsingDoc ? "Parsing..." : "Upload File"}
                  <input
                    type="file"
                    accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.md"
                    disabled={parsingDoc || creatingProduct}
                    onChange={handleDocumentImport}
                    className="sr-only"
                  />
                </label>
              </div>
              {docParseStatus && (
                <p className="mt-2 text-[11px] text-emerald-300">{docParseStatus}</p>
              )}
            </div>
            <div>
              <label htmlFor="custom-prod-name" className="mb-1.5 block font-medium text-zinc-300">
                Product / Service Name *
              </label>
              <input
                id="custom-prod-name"
                required
                minLength={2}
                maxLength={180}
                autoFocus
                value={customName}
                onChange={(e) => setCustomName(e.target.value)}
                placeholder="e.g., CloudCRM Pro Annual Plan"
                className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="custom-prod-cat" className="mb-1.5 block font-medium text-zinc-300">
                  Category
                </label>
                <input
                  id="custom-prod-cat"
                  maxLength={80}
                  value={customCategory}
                  onChange={(e) => setCustomCategory(e.target.value)}
                  placeholder="e.g., EdTech / B2B SaaS"
                  className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="custom-prod-price" className="mb-1.5 block font-medium text-zinc-300">
                  Selling Price (₹ INR) *
                </label>
                <input
                  id="custom-prod-price"
                  required
                  type="number"
                  min={1}
                  step="any"
                  value={customPrice}
                  onChange={(e) => setCustomPrice(e.target.value)}
                  placeholder="e.g., 15000"
                  className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 font-mono text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label htmlFor="custom-prod-desc" className="mb-1.5 block font-medium text-zinc-300">
                What does it do? * <span className="font-normal text-zinc-500">(min 8 chars)</span>
              </label>
              <textarea
                id="custom-prod-desc"
                required
                minLength={8}
                maxLength={1500}
                rows={2}
                value={customDesc}
                onChange={(e) => setCustomDesc(e.target.value)}
                placeholder="Core features, delivery format, and promise..."
                className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="custom-prod-usp" className="mb-1.5 block font-medium text-zinc-300">
                Strongest Proof / Guarantee / USP
              </label>
              <input
                id="custom-prod-usp"
                value={customUsp}
                onChange={(e) => setCustomUsp(e.target.value)}
                placeholder="e.g., 14-day refund + dedicated onboarding manager"
                className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="custom-comp-name" className="mb-1.5 block font-medium text-zinc-300">
                  Main Competitor
                </label>
                <input
                  id="custom-comp-name"
                  value={customCompName}
                  onChange={(e) => setCustomCompName(e.target.value)}
                  placeholder="e.g., Zoho / Cheaper Alternative"
                  className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="custom-comp-price" className="mb-1.5 block font-medium text-zinc-300">
                  Competitor Price (₹)
                </label>
                <input
                  id="custom-comp-price"
                  type="number"
                  min={0}
                  step="any"
                  value={customCompPrice}
                  onChange={(e) => setCustomCompPrice(e.target.value)}
                  placeholder="e.g., 9000"
                  className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 font-mono text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
                />
              </div>
            </div>

            <div className="mt-5 flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={creatingProduct}
                onClick={() => customDialogRef.current?.close()}
                className="rounded-xl border border-white/[0.1] px-4 py-2 text-zinc-300 transition hover:bg-white/[0.06] disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={creatingProduct}
                className="rounded-xl bg-violet-600 px-4 py-2 font-semibold text-white transition hover:bg-violet-500 disabled:opacity-50"
              >
                {creatingProduct ? "Saving..." : "Save & Select"}
              </button>
            </div>
          </form>
        ) : guidedStep === 1 ? (
          <form onSubmit={handleGenerateGuidedQuestions} className="mt-5 space-y-3.5 text-xs">
            <p className="rounded-xl border border-violet-500/20 bg-violet-500/[0.07] px-3.5 py-2.5 text-[11px] leading-relaxed text-violet-200">
              <strong>Step 1 of 2:</strong> Enter your product basics and we&apos;ll generate tailored discovery questions to verify proof, pricing anchors, and objections.
            </p>
            <div>
              <label htmlFor="guided-prod-name" className="mb-1.5 block font-medium text-zinc-300">
                Product / Service Name *
              </label>
              <input
                id="guided-prod-name"
                required
                minLength={2}
                maxLength={180}
                value={customName}
                onChange={(e) => setCustomName(e.target.value)}
                placeholder="e.g., FlowSync B2B CRM Annual"
                className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="guided-prod-cat" className="mb-1.5 block font-medium text-zinc-300">
                  Category
                </label>
                <input
                  id="guided-prod-cat"
                  maxLength={80}
                  value={customCategory}
                  onChange={(e) => setCustomCategory(e.target.value)}
                  placeholder="e.g., B2B SaaS / Health / EdTech"
                  className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="guided-prod-price" className="mb-1.5 block font-medium text-zinc-300">
                  Selling Price (₹ INR) *
                </label>
                <input
                  id="guided-prod-price"
                  required
                  type="number"
                  min={1}
                  step="any"
                  value={customPrice}
                  onChange={(e) => setCustomPrice(e.target.value)}
                  placeholder="e.g., 45000"
                  className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 font-mono text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label htmlFor="guided-prod-desc" className="mb-1.5 block font-medium text-zinc-300">
                What does it do? * <span className="font-normal text-zinc-500">(min 8 chars)</span>
              </label>
              <textarea
                id="guided-prod-desc"
                required
                minLength={8}
                maxLength={1500}
                rows={2}
                value={customDesc}
                onChange={(e) => setCustomDesc(e.target.value)}
                placeholder="Core problem solved, target buyer, and deliverables..."
                className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
              />
            </div>

            <div className="mt-5 flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={loadingQuestions}
                onClick={() => customDialogRef.current?.close()}
                className="rounded-xl border border-white/[0.1] px-4 py-2 text-zinc-300 transition hover:bg-white/[0.06] disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={loadingQuestions}
                className="inline-flex items-center gap-2 rounded-xl bg-violet-600 px-4 py-2 font-semibold text-white transition hover:bg-violet-500 disabled:opacity-50"
              >
                {loadingQuestions ? (
                  <>
                    <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/30 border-t-white" />
                    Generating Questions...
                  </>
                ) : (
                  "Next: Tailor Playbook →"
                )}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={handleFinalizeGuidedProduct} className="mt-5 space-y-3.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-500/20 bg-emerald-500/[0.06] px-3.5 py-2.5 text-[11px] text-emerald-200">
              <span>
                <strong>Step 2 of 2:</strong> Answers become <strong>Verified Facts</strong>; blank fields become clearly labeled <strong>AI Assumptions</strong>.
              </span>
              {guidedIsFallback && (
                <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-200">
                  Template Qs
                </span>
              )}
            </div>

            <div className="max-h-[45vh] space-y-3 overflow-y-auto pr-1">
              {guidedQuestions.map((q, idx) => (
                <div key={q.id}>
                  <label htmlFor={`guided-q-${q.id}`} className="mb-1.5 block font-medium text-zinc-200">
                    {idx + 1}. {q.question}
                  </label>
                  <input
                    id={`guided-q-${q.id}`}
                    value={guidedAnswers[q.id] || ""}
                    onChange={(e) =>
                      setGuidedAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))
                    }
                    placeholder={q.placeholder}
                    className="w-full rounded-xl border border-white/[0.1] bg-[#090a0f] px-3.5 py-2.5 text-zinc-100 placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
                  />
                </div>
              ))}
            </div>

            <div className="mt-5 flex justify-between gap-2 pt-2">
              <button
                type="button"
                disabled={creatingProduct}
                onClick={() => {
                  setGuidedStep(1);
                  setCustomError(null);
                }}
                className="rounded-xl border border-white/[0.1] px-3.5 py-2 text-zinc-300 transition hover:bg-white/[0.06] disabled:opacity-50"
              >
                ← Back
              </button>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={creatingProduct}
                  onClick={() => customDialogRef.current?.close()}
                  className="rounded-xl border border-white/[0.1] px-4 py-2 text-zinc-300 transition hover:bg-white/[0.06] disabled:opacity-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creatingProduct}
                  className="rounded-xl bg-emerald-600 px-4 py-2 font-semibold text-white transition hover:bg-emerald-500 disabled:opacity-50"
                >
                  {creatingProduct ? "Building Playbook..." : "Save Verified Playbook"}
                </button>
              </div>
            </div>
          </form>
        )}
      </dialog>

      {/* Modal 2: Microphone Consent */}
      <dialog
        ref={consentDialogRef}
        aria-labelledby={consentModalTitleId}
        onClick={(e) => {
          if (e.target === consentDialogRef.current && !savingConsent) {
            consentDialogRef.current.close();
          }
        }}
        onClose={() => {
          if (consentDialogRef.current) consentDialogRef.current.returnValue = "";
          pendingLaunchOptsRef.current = null;
          setConsentError(null);
        }}
        className="m-auto w-[calc(100%-2rem)] max-w-md rounded-3xl border border-white/[0.1] bg-[#12131c] p-6 text-zinc-100 shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3">
          <h2 id={consentModalTitleId} className="text-lg font-bold text-white">
            Microphone &amp; Transcript Consent
          </h2>
          <button
            type="button"
            aria-label="Close modal"
            disabled={savingConsent}
            onClick={() => consentDialogRef.current?.close()}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-white/[0.08] bg-white/[0.03] text-zinc-400 transition hover:bg-white/[0.08] hover:text-white disabled:opacity-40"
          >
            ✕
          </button>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-zinc-400">
          Your spoken audio is transcribed to run the sales simulation and generate your post-call debrief. Transcripts stay on your local machine and can be deleted in one click from the debrief screen.
        </p>
        {consentError && (
          <div
            role="alert"
            className="mt-3 rounded-xl border border-rose-500/35 bg-rose-500/15 px-3 py-2 text-xs text-rose-200"
          >
            {consentError}
          </div>
        )}
        <div className="mt-6 flex justify-end gap-2 text-xs">
          <button
            type="button"
            disabled={savingConsent}
            onClick={() => consentDialogRef.current?.close()}
            className="rounded-xl border border-white/[0.1] px-4 py-2 text-zinc-300 transition hover:bg-white/[0.06] disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            autoFocus
            disabled={savingConsent || launching}
            onClick={handleAcceptConsent}
            className="rounded-xl bg-emerald-600 px-4 py-2 font-semibold text-white transition hover:bg-emerald-500 disabled:opacity-50"
          >
            {savingConsent ? "Saving..." : "I Agree — Start Call"}
          </button>
        </div>
      </dialog>
    </div>
  );
}
