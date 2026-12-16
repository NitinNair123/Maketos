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

    app_name: str = "SalesSim AI — Voice Customer Simulator"
    database_url: str = "sqlite+aiosqlite:///./sales_sim.db"
    frontend_origin: str = "http://localhost:3000"

    # LLM Keys (Free Tiers Supported)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # Voice Keys (Sarvam + ElevenLabs Free Credits)
    sarvam_api_key: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_model_id: str = "eleven_flash_v2_5"

    # Voice selection policy: auto | sarvam | elevenlabs | silent_dev
    default_voice_strategy: str = "auto"

    # Credit & Quota Protection Caps
    sarvam_char_budget_limit: int = 50_000
    elevenlabs_char_budget_limit: int = 18_000
    daily_llm_turn_limit: int = 400


settings = Settings()
