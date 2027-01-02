"""Domain schemas for the 6-Engine Customer World Model and Sanitized Disclosure Barrier."""

from typing import Literal
from pydantic import BaseModel, Field


class PinnedVoiceProfile(BaseModel):
    """Assigned ONCE per customer at creation so their voice never shifts mid-call or in follow-ups."""

    provider: Literal["sarvam", "elevenlabs", "gemini", "gemini_live", "browser_fallback"]
    voice_id: str
    voice_label: str
    gender: Literal["male", "female"]
    language_code: str  # e.g., "hi-IN" or "en-IN"


class PriceProfile(BaseModel):
    product_selling_price: float
    expected_price: float
    comfortable_price: float
    initial_reservation_price: float
    current_reservation_price: float
    hard_budget_cap: float
    buyer_value_orientation: Literal["budget_conscious", "balanced", "quality_conscious"]
    budget_disclosure_style: Literal["open", "guarded", "negotiating_lowball", "context_dependent"]
    lowest_rep_offered_price: float | None = None


class DeceptionAndTruthLayer(BaseModel):
    # 1. Actual Reality (Hidden Vault)
    true_budget: float
    true_competitor_name: str | None = None
    true_competitor_price: float | None = None
    true_purchase_urgency: int = Field(default=55, ge=0, le=100)
    convertibility: Literal["convertible", "hard_convertible", "unconvertible_bad_fit"] = "convertible"
    unconvertible_reason: str | None = None

    # 2. Beliefs & Past Experiences
    past_purchase_experience: str
    misconceptions: list[str] = Field(default_factory=list)
    unresolved_misconceptions: list[str] = Field(default_factory=list)
    objection_progress: dict[str, int] = Field(default_factory=dict)
    skepticism_triggers: list[str] = Field(default_factory=list)

    # 3. Strategic Deception & Bluffs
    claimed_budget: float | None = None
    claimed_competitor_offer: float | None = None
    polite_brushoff_excuses: list[str] = Field(default_factory=list)

    # 4. Live Consistency Ledger (what customer already stated aloud)
    claims_made_to_rep: list[str] = Field(default_factory=list)


class DecisionAuthorityProfile(BaseModel):
    authority_type: Literal["independent", "influenced", "shared", "gatekeeper", "delegated"] = "independent"
    final_decision_maker: str = "self"
    approval_required: bool = False
    stakeholder_objections: list[str] = Field(default_factory=list)
    uses_authority_as_fake_excuse: bool = False
    approval_addressed: bool = False


class BeliefDimension(BaseModel):
    """Continuous Bayesian belief state for a latent buyer dimension (mean belief + epistemic doubt)."""

    mean: float = Field(default=0.30, ge=0.0, le=1.0)
    uncertainty: float = Field(default=0.45, ge=0.05, le=0.95)


class CognitiveBuyerState(BaseModel):
    """Computational cognitive state: Bayesian POMDP beliefs, ToM intent, System-1/2 load, Prospect utility."""

    # 1. Bayesian POMDP belief distributions over latent dimensions
    need_alignment: BeliefDimension = Field(
        default_factory=lambda: BeliefDimension(mean=0.25, uncertainty=0.50)
    )
    value_certainty: BeliefDimension = Field(
        default_factory=lambda: BeliefDimension(mean=0.28, uncertainty=0.52)
    )
    risk_safety: BeliefDimension = Field(
        default_factory=lambda: BeliefDimension(mean=0.35, uncertainty=0.48)
    )
    price_fairness: BeliefDimension = Field(
        default_factory=lambda: BeliefDimension(mean=0.40, uncertainty=0.40)
    )

    # 2. Bayesian Theory of Mind (ToM) over salesperson intent: P(Trusted Advisor | utterances)
    advisor_posterior: float = Field(default=0.38, ge=0.02, le=0.98)
    costly_honesty_observed: int = 0

    # 3. Dual-Process Cognitive Load (Kahneman System-1 vs. System-2 bandwidth)
    cognitive_load: float = Field(default=0.25, ge=0.0, le=1.0)
    system_mode: Literal["system1_overloaded", "system1_guarded", "system2_analytical"] = (
        "system1_guarded"
    )

    # 4. Prospect Theory + Multi-Attribute Utility (MAUT) & Peak-End Memory
    net_utility: float = 0.0
    decision_evidence: float = 0.0
    peak_utility: float = 0.0
    trough_utility: float = 0.0
    peak_end_score: float = 0.0


class ConvictionFlags(BaseModel):
    """Explicit milestone flags that must flip True before a convertible buyer can agree to buy."""

    need_discovered: bool = False
    value_proven: bool = False
    objections_resolved: bool = False
    risk_addressed: bool = False
    price_accepted: bool = False
    authority_aligned: bool = False
    trainee_turns_completed: int = 0


CallAvailability = Literal["available", "distracted", "limited"]


class DynamicPsychologicalState(BaseModel):
    archetype_key: str
    permanent_personality: list[str]
    knowledge_profile: Literal[
        "uninformed",
        "casual_researcher",
        "well_informed",
        "experienced_buyer",
        "confidently_misinformed",
    ]
    language_style: Literal[
        "hinglish",
        "english",
        "hindi",
        "tamil",
        "telugu",
        "kannada",
        "bengali",
        "marathi",
        "gujarati",
        "malayalam",
        "punjabi",
        "odia",
    ] = "hinglish"
    call_type: Literal["cold_call", "warm_inbound"] = "warm_inbound"
    verbosity: Literal["blunt_short", "moderate", "talkative"] = "blunt_short"
    directness: Literal["direct", "indirect_polite"] = "direct"
    response_style: Literal["practical", "reflective", "reserved", "inquisitive"] = "practical"
    # One draw per call, shared by snapshots, reconnects and both speakers.
    call_availability: CallAvailability = "available"
    initial_mood: str = "cautious"
    current_emotion: str = "guarded"
    trust_score: int = Field(default=42, ge=0, le=100)
    patience_score: int = Field(default=68, ge=0, le=100)
    perceived_value_score: int = Field(default=40, ge=0, le=100)
    interruption_count: int = 0
    conversational_friction: int = Field(default=0, ge=0, le=3)
    can_purchase_gate: bool = False
    should_hangup_gate: bool = False
    conviction_flags: ConvictionFlags = Field(default_factory=ConvictionFlags)
    cognitive: CognitiveBuyerState = Field(default_factory=CognitiveBuyerState)
    deal_outcome: Literal["in_progress", "purchased", "hung_up", "deferred_followup", "disqualified_cleanly"] = (
        "in_progress"
    )


class CustomerPublicIdentity(BaseModel):
    full_name: str
    age: int
    profession: str
    city: str
    lead_source: str
    background_summary: str
    known_requirement: str
    speaking_style: str = "natural conversational Indian phone caller"


class PersonaSelfMemory(BaseModel):
    """Grounded personal dossier so the customer always knows who they are and never contradicts themselves."""

    buying_for: str = ""
    current_situation: str = ""
    specific_pain_point: str = ""
    daily_context: str = ""
    usual_schedule: str = ""
    family_or_team_context: str = ""
    current_alternative_used: str = ""
    personal_facts_disclosed: list[str] = Field(default_factory=list)


class CustomerWorldState(BaseModel):
    """Complete customer state snapshot persisted on Customer and snapshotted on every SessionTurn."""

    identity: CustomerPublicIdentity
    self_memory: PersonaSelfMemory = Field(default_factory=PersonaSelfMemory)
    pinned_voice: PinnedVoiceProfile
    price: PriceProfile
    truth: DeceptionAndTruthLayer
    authority: DecisionAuthorityProfile
    psych: DynamicPsychologicalState
    coaching_flags: list[str] = Field(default_factory=list)
    provider_mode: Literal[
        "gemini_live_webrtc",
        "gemini_duplex_webrtc",
        "gemini_all",
        "hybrid_cf_gemini",
        "gemini_sarvam_voice",
        "legacy",
    ] = "legacy"


class SanitizedSpeakerPromptState(BaseModel):
    """Information-Barrier output: safe instructions for the Speaking LLM with ZERO raw hidden numbers."""

    persona_summary: str
    self_memory_summary: str = ""
    relationship_memory_summary: str = ""
    communication_rules: str
    current_emotion_and_tone: str
    budget_instruction: str
    competitor_claim_instruction: str
    active_objections_to_press: list[str]
    prior_claims_you_must_not_contradict: list[str]
    shared_document_context: str = "No documents shared on this call yet."
    closing_permission: str
    must_end_call_now: bool
