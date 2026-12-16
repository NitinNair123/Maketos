"""Pluggable Voice Provider Interfaces for STT and Pinned-Customer TTS."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class STTResult:
    transcript: str
    provider: str
    latency_ms: int


@dataclass
class TTSResult:
    audio_base64: str | None
    mime_type: str
    provider: str
    voice_id: str
    characters_billed: int
    latency_ms: int
    use_browser_speech_fallback: bool = False


class STTProvider(ABC):
    @abstractmethod
    async def transcribe(self, audio_bytes: bytes, filename: str, language_hint: str) -> STTResult:
        raise NotImplementedError


class TTSProvider(ABC):
    @abstractmethod
    async def synthesize(
        self,
        text: str,
        voice_id: str,
        language_code: str,
        emotion: str,
    ) -> TTSResult:
        raise NotImplementedError
