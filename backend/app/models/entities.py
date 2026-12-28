"""SQLAlchemy 2.0 ORM Models — Individual-Learner MVP active with full Phase 2–4 hooks pre-wired."""

import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class User(Base):
    """Individual learner profile today; supports Admin (full) vs Limited accounts and Phase 4 B2B org_id."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    auth_provider: Mapped[str] = mapped_column(String(32), default="local")
    display_name: Mapped[str] = mapped_column(String(120), default="Solo Learner")
    org_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)  # Phase 4 B2B hook
    role: Mapped[str] = mapped_column(String(32), default="learner")  # admin | limited | learner | manager
    access_tier: Mapped[str] = mapped_column(String(32), default="limited")  # full | limited
    private_coaching: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=1)
    daily_session_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    daily_turn_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    daily_tts_char_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    daily_translate_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_custom_products: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sarvam_credit_limit: Mapped[float | None] = mapped_column(Float, nullable=True)
    sarvam_credits_reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    learning_mode: Mapped[str] = mapped_column(String(32), default="self_directed")  # guided | self_directed (Phase 2)
    voice_recording_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    skill_profile_json: Mapped[dict] = mapped_column(JSON, default=dict)  # Phase 2 longitudinal skill matrix
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Product(Base):
    """Supports pre-built playbooks, Phase 1 quick custom products, and Phase 1b hybrid Q&A facts vs assumptions."""

    __tablename__ = "products"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    org_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)  # Phase 4 B2B hook
    name: Mapped[str] = mapped_column(String(180))
    category: Mapped[str] = mapped_column(String(80), default="EdTech")
    selling_price: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    short_description: Mapped[str] = mapped_column(Text)
    target_buyer_summary: Mapped[str] = mapped_column(Text)
    verified_facts_json: Mapped[dict] = mapped_column(JSON, default=dict)
    inferred_assumptions_json: Mapped[dict] = mapped_column(JSON, default=dict)  # Phase 1b hybrid onboarding hook
    is_builtin_template: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Customer(Base):
    """Persistent AI customer entity holding the full CustomerWorldState + cross-call memory for Phase 2/3."""

    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    product_id: Mapped[str] = mapped_column(String(36), ForeignKey("products.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    difficulty: Mapped[str] = mapped_column(String(24), default="medium")  # easy | medium | hard
    generation_mode: Mapped[str] = mapped_column(String(24), default="archetype")  # archetype | random
    pinned_voice_provider: Mapped[str] = mapped_column(String(32))
    pinned_voice_id: Mapped[str] = mapped_column(String(80))
    world_state_json: Mapped[dict] = mapped_column(JSON)
    relationship_memory_json: Mapped[list] = mapped_column(JSON, default=list)  # Phase 2 multi-call memory hook
    pipeline_stage: Mapped[str] = mapped_column(String(40), default="new_lead")  # Phase 3 Virtual CRM hook
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SimulationSession(Base):
    """Single call/chat interaction; supports Phase 2 isolated retry branches & Phase 3 multi-channel."""

    __tablename__ = "simulation_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    product_id: Mapped[str] = mapped_column(String(36), ForeignKey("products.id"))
    customer_id: Mapped[str] = mapped_column(String(36), ForeignKey("customers.id"), index=True)

    # Phase 1b / 2 / 3 future-proof columns
    channel_type: Mapped[str] = mapped_column(String(24), default="voice")  # voice | chatbox | email | whatsapp
    lead_info_level: Mapped[str] = mapped_column(String(24), default="basic")  # minimal | basic | detailed | custom
    practice_skill_focus: Mapped[str] = mapped_column(String(48), default="general_selling")
    parent_session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)  # Phase 2 retry branch parent
    branch_from_turn_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_practice_branch: Mapped[bool] = mapped_column(Boolean, default=False)

    prompt_version: Mapped[str] = mapped_column(String(40))
    recording_consent_granted: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="active")  # active | completed
    final_outcome: Mapped[str] = mapped_column(String(40), default="in_progress")
    final_agreed_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SessionTurn(Base):
    """Every turn stores an immutable state_snapshot_json + latency & audio offset for Replay & Branch Retry."""

    __tablename__ = "session_turns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("simulation_sessions.id"), index=True)
    turn_index: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(24))  # trainee | customer
    transcript: Mapped[str] = mapped_column(Text)
    detected_price_offer: Mapped[float | None] = mapped_column(Float, nullable=True)
    rubric_tags_json: Mapped[list] = mapped_column(JSON, default=list)
    state_snapshot_json: Mapped[dict] = mapped_column(JSON)
    audio_offset_ms: Mapped[int] = mapped_column(Integer, default=0)  # Phase 2 synced audio replay hook
    stt_latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    llm_latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    tts_latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CoachingDebrief(Base):
    """Post-session 4-Part Coaching Report + Behind-the-Curtain hidden reality diff."""

    __tablename__ = "coaching_debriefs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("simulation_sessions.id"), unique=True)
    report_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CreditUsageLedger(Base):
    """Tracks free-tier Sarvam, ElevenLabs, and LLM usage so credits never unexpectedly run dry."""

    __tablename__ = "credit_usage_ledger"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    provider: Mapped[str] = mapped_column(String(32), index=True)  # sarvam | elevenlabs | gemini | groq
    unit_type: Mapped[str] = mapped_column(String(24))  # characters | seconds | turns
    units_used: Mapped[int] = mapped_column(Integer, default=0)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProactiveEvent(Base):
    """Phase 3 hook: Autonomous customer callbacks, follow-up pings, and broken-promise alerts."""

    __tablename__ = "proactive_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    customer_id: Mapped[str] = mapped_column(String(36), ForeignKey("customers.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(48))  # callback | broken_promise | bought_competitor
    channel_type: Mapped[str] = mapped_column(String(24), default="voice")
    message_payload: Mapped[str] = mapped_column(Text)
    trigger_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    is_consumed: Mapped[bool] = mapped_column(Boolean, default=False)


class SessionDocument(Base):
    """In-call shared document (PDF brochure, pricing sheet, SLA) indexed for mid-call RAG & vocal verification."""

    __tablename__ = "session_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("simulation_sessions.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    parser_provider: Mapped[str] = mapped_column(String(48), default="local_text_fallback")
    full_text: Mapped[str] = mapped_column(Text, default="")
    chunks_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CoachAssignment(Base):
    __tablename__ = "coach_assignments"
    trainee_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    coach_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class CoachNote(Base):
    __tablename__ = "coach_notes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    trainee_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    coach_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
