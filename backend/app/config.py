from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"
LOCAL_ENV = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[str(ROOT_ENV), str(LOCAL_ENV)],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PitchCraft — AI Voice Sales Simulator"
    database_url: str = "sqlite+aiosqlite:///./sales_sim.db"
    frontend_origin: str = "http://localhost:3000"

    # LLM Keys & Routing (Sarvam 105B Primary for Hackathon + Groq/Gemini Fallback)
    llm_primary_provider: str = "sarvam"  # sarvam | groq | gemini
    default_provider_mode: str = "legacy"  # legacy | gemini_all | hybrid_cf_gemini | gemini_sarvam_voice
    sarvam_llm_model: str = "sarvam-105b-conversations"
    sarvam_token_factory_model: str = "glm5.3-flash"
    sarvam_prism_model: str = "sarvam-prism"
    gemini_api_key: str = ""
    gemini_delivery_model: str = "gemini-3.1-flash-lite"
    # Feature flag for optional CPU ONNX speech-student-v1 acoustic check (disabled pending large-scale v3 training)
    enable_speech_student_model: bool = False
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_live_model: str = "gemini-live-1"
    gemini_duplex_model: str = "gemini-live-duplex-1"
    gemini_stt_model: str = "gemini-transcribe-1"
    gemini_tts_model: str = "gemini-3.8-flash-lite-tts"
    gemini_rubric_model: str = ""  # Optional lighter/faster model for async rubric judge; defaults to gemini_model
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    cloudflare_whisper_model: str = "@cf/openai/whisper-large-v3-turbo"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # Voice & Translation Keys (Sarvam-First + ElevenLabs Fallback)
    sarvam_api_key: str = ""
    sarvam_stt_model: str = "saaras:v4"
    sarvam_dictate_model: str = "dictate-v1"
    sarvam_voice_agent_token: str = ""
    @property
    def widget_configured(self) -> bool:
        return self.sarvam_widget_version > 0 and all(v.strip() for v in (
            self.sarvam_widget_api_key, self.sarvam_voice_agent_id,
            self.sarvam_voice_agent_workspace_id, self.sarvam_voice_agent_org_id,
        ))

    sarvam_widget_api_key: str = ""
    sarvam_widget_version: int = 0
    sarvam_voice_agent_org_id: str = ""
    sarvam_voice_agent_workspace_id: str = ""
    sarvam_voice_agent_connection_id: str = ""
    sarvam_voice_agent_phone: str = ""
    sarvam_voice_agent_version: int = 0
    sarvam_voice_agent_id: str = ""
    sarvam_voice_agent_webhook_secret: str = ""
    sarvam_voice_agent_base_url: str = "https://apps.sarvam.ai/api"
    sarvam_content_studio_base_url: str = "https://api.sarvam.ai"
    sarvam_cowork_mcp_secret: str = ""
    sarvam_practice_agent_id: str = ""
    sarvam_practice_owner_id: str = ""
    sarvam_tts_model: str = "bulbul:v4-flash"
    # Optional private-beta TTS model ID (kept in local .env only; empty = disabled)
    sarvam_tts_beta_model: str = ""
    sarvam_translate_model: str = "mayura:v1"
    elevenlabs_api_key: str = ""
    elevenlabs_model_id: str = "eleven_flash_v2_5"

    # Voice selection policy: auto | sarvam | elevenlabs | silent_dev
    default_voice_strategy: str = "sarvam"

    # Deployment & Security
    environment: str = "development"  # development | production
    cors_origins: str = ""  # Optional comma-separated extra allowed origins
    auth_secret_key: str = ""  # >= 32 random chars required in production
    access_token_expire_minutes: int = 480
    cookie_name: str = "salessim_session"
    cookie_secure: bool | None = None
    cookie_samesite: str = "lax"
    allow_public_signup: bool = False
    allow_guest_demo: bool = True
    disable_api_docs: bool | None = None

    # Seeded Accounts (Admin = Full API Access, Limited = Quota-Protected)
    admin_username: str = "admin"
    admin_email: str = "admin@salessim.local"
    admin_password: str = ""
    limited_username: str = "demo"
    limited_email: str = "demo@salessim.local"
    limited_password: str = ""

    # Default Quotas for Limited Account Tier
    limited_daily_session_limit: int = 15
    limited_daily_turn_limit: int = 80
    limited_daily_tts_char_limit: int = 3_000
    limited_daily_translate_limit: int = 2
    limited_max_custom_products: int = 1
    limited_allow_voice_api: bool = True
    limited_allow_elevenlabs: bool = False
    limited_sarvam_credit_limit: float = 100.0
    # Conservative unit-to-credit weights for auto-locking guest accounts above 100 Sarvam credits
    sarvam_credit_per_tts_char: float = 0.003
    sarvam_credit_per_stt_request: float = 0.25
    sarvam_credit_per_translate_char: float = 0.002
    sarvam_credit_per_llm_turn: float = 0.20

    # Credit & Quota Protection Caps
    sarvam_char_budget_limit: int = 50_000
    elevenlabs_char_budget_limit: int = 18_000
    daily_llm_turn_limit: int = 400

    @property
    def is_production(self) -> bool:
        return (self.environment or "").strip().lower() in {"prod", "production"}

    @property
    def resolved_cookie_secure(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.is_production

    @property
    def resolved_disable_api_docs(self) -> bool:
        if self.disable_api_docs is not None:
            return self.disable_api_docs
        return self.is_production

    @property
    def allowed_origins_list(self) -> list[str]:
        origins: list[str] = []
        if self.frontend_origin and self.frontend_origin.strip():
            origins.append(self.frontend_origin.strip().rstrip("/"))
        if not self.is_production:
            for dev_origin in ("http://localhost:3000", "http://127.0.0.1:3000"):
                if dev_origin not in origins:
                    origins.append(dev_origin)
        if self.cors_origins and self.cors_origins.strip():
            for raw in self.cors_origins.split(","):
                cleaned = raw.strip().rstrip("/")
                if cleaned and cleaned not in origins:
                    origins.append(cleaned)
        return origins


settings = Settings()
