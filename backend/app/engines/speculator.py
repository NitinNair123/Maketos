"""Speculative Input Chunking & LLM Pre-Warming Registry (ChatGPT Voice Mode style).

Pre-warms ONLY LLM text tokens in memory on trainee micro-pauses (>= 4 words).
STRICTLY ZERO TTS synthesis and ZERO DB mutations occur during speculation.
"""

import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
import logging
import re
import time
from app.engines.llm_client import llm_router
from app.engines.offer_parser import SyncTurnSignals
from app.models.domain import CustomerWorldState
from app.providers_modes import get_llm_order

logger = logging.getLogger(__name__)

SPECULATION_TTL_SECONDS = 20.0


def voice_order(state: CustomerWorldState, *, at_endpoint: bool = False) -> list[str]:
    """Only reorder the two existing B1 providers when recognition has already
    ended. Keep Gemini first for early drafts and decisions about a purchase.
    """
    order = get_llm_order(state.provider_mode)
    if (at_endpoint and state.provider_mode == "gemini_sarvam_voice"
            and state.psych.language_style in {"hindi", "hinglish"}
            and state.psych.deal_outcome == "in_progress"
            and not state.psych.can_purchase_gate and order[:2] == ["gemini", "sarvam"]):
        return ["sarvam", "gemini", *order[2:]]
    return order


def voice_token_limit(state: CustomerWorldState) -> int:
    return {"blunt_short": 85, "moderate": 130, "talkative": 175}.get(state.psych.verbosity, 130)


_NORM_RE = re.compile(r"[^a-z0-9\u0900-\u0d7f]+", re.I)


def normalize_transcript(text: str) -> str:
    return _NORM_RE.sub(" ", (text or "").lower()).strip()


def transcripts_match(spec_norm: str, final_norm: str, same_utterance: bool) -> bool:
    if not spec_norm or not final_norm:
        return False
    if spec_norm == final_norm:
        return True
    if not same_utterance:
        return False
    shorter, longer = (spec_norm, final_norm) if len(spec_norm) <= len(final_norm) else (final_norm, spec_norm)
    # A short suffix can reverse consent or finish a price, date or farewell.
    # Only harmless trailing speech disfluencies may reuse a partial response.
    if longer.startswith(shorter + " ") and (len(shorter) / len(longer)) >= 0.92:
        return longer[len(shorter):].strip() in {"um", "uh", "erm"}
    return False


@dataclass
class SpeculativeSlot:
    session_id: str
    utterance_id: str
    transcript: str
    normalized_transcript: str
    created_at: float
    updated_state: CustomerWorldState
    sync_signals: SyncTurnSignals
    interrupted: bool = False
    history_size: int | None = None
    tokens: list[tuple[str, str]] = field(default_factory=list)
    done: bool = False
    error: Exception | None = None
    notify: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None

    async def iter_tokens(self) -> AsyncGenerator[tuple[str, str], None]:
        """Yields all pre-warmed and live-streaming (delta, provider) pairs seamlessly."""
        idx = 0
        while True:
            while idx < len(self.tokens):
                yield self.tokens[idx]
                idx += 1
            if self.done:
                break
            self.notify.clear()
            # Re-check after clearing in case a token arrived concurrently
            if idx < len(self.tokens) or self.done:
                continue
            await self.notify.wait()

    def cancel(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
        self.done = True
        self.notify.set()


class SpeculatorRegistry:
    """Loop-safe in-memory registry for rolling input buffers & speculative LLM token streams."""

    def __init__(self, ttl_seconds: float = SPECULATION_TTL_SECONDS) -> None:
        self._ttl = ttl_seconds
        self._slots: dict[tuple[int, str], SpeculativeSlot] = {}
        self._rolling: dict[tuple[int, str, str], tuple[str, float]] = {}

    def _loop_id(self) -> int:
        return id(asyncio.get_running_loop())

    def _prune_expired(self) -> None:
        now = time.monotonic()
        for key, slot in list(self._slots.items()):
            if now - slot.created_at > self._ttl:
                slot.cancel()
                self._slots.pop(key, None)
        for rkey, (_, ts) in list(self._rolling.items()):
            if now - ts > self._ttl:
                self._rolling.pop(rkey, None)

    def update_rolling_transcript(
        self,
        session_id: str,
        utterance_id: str,
        partial_transcript: str | None = None,
        appended_chunk: str | None = None,
    ) -> str:
        self._prune_expired()
        rkey = (self._loop_id(), session_id, utterance_id)
        existing_text = self._rolling.get(rkey, ("", 0.0))[0]

        if partial_transcript is not None and partial_transcript.strip():
            new_text = partial_transcript.strip()
        elif appended_chunk and appended_chunk.strip():
            chunk = appended_chunk.strip()
            new_text = f"{existing_text} {chunk}".strip() if existing_text else chunk
        else:
            new_text = existing_text

        self._rolling[rkey] = (new_text, time.monotonic())
        return new_text

    def get_rolling_transcript(self, session_id: str, utterance_id: str) -> str | None:
        self._prune_expired()
        entry = self._rolling.get((self._loop_id(), session_id, utterance_id))
        return entry[0] if entry and entry[0] else None

    def start_speculation(
        self,
        session_id: str,
        utterance_id: str,
        transcript: str,
        updated_state: CustomerWorldState,
        sync_signals: SyncTurnSignals,
        system_prompt: str,
        recent_msgs: list[dict[str, str]],
        interrupted: bool = False,
        history_size: int | None = None,
        focus: str = "",
        at_endpoint: bool = False,
    ) -> SpeculativeSlot:
        self._prune_expired()
        skey = (self._loop_id(), session_id)
        prev = self._slots.pop(skey, None)
        if prev is not None:
            prev.cancel()

        slot = SpeculativeSlot(
            session_id=session_id,
            utterance_id=utterance_id,
            transcript=transcript,
            normalized_transcript=normalize_transcript(transcript),
            created_at=time.monotonic(),
            updated_state=updated_state.model_copy(deep=True),
            sync_signals=sync_signals,
            interrupted=interrupted,
            history_size=history_size,
        )

        async def _runner() -> None:
            try:
                async for delta, prov in llm_router.generate_stream(
                    system_prompt=system_prompt,
                    messages=recent_msgs,
                    max_tokens=voice_token_limit(slot.updated_state),
                    temperature=0.78,
                    provider_order_override=voice_order(slot.updated_state, at_endpoint=at_endpoint),
                    session_affinity=session_id,
                    **({"early_voice": True} if focus in {"permission", "price"} else {}),
                ):
                    slot.tokens.append((delta, prov))
                    slot.notify.set()
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.warning("Speculative stream failed for session %s: %s", session_id, exc)
                slot.error = exc
            finally:
                slot.done = True
                slot.notify.set()

        slot.task = asyncio.create_task(_runner())
        self._slots[skey] = slot
        return slot

    def claim_matching_slot(
        self,
        session_id: str,
        final_transcript: str,
        utterance_id: str | None = None,
        interrupted: bool = False,
        history_size: int | None = None,
    ) -> SpeculativeSlot | None:
        self._prune_expired()
        skey = (self._loop_id(), session_id)
        slot = self._slots.pop(skey, None)
        if slot is None:
            return None

        final_norm = normalize_transcript(final_transcript)
        same_utt = bool(utterance_id and slot.utterance_id == utterance_id)
        if (slot.interrupted == interrupted and slot.error is None
                and (slot.history_size is None or slot.history_size == history_size)
                and transcripts_match(slot.normalized_transcript, final_norm, same_utterance=same_utt)):
            return slot

        # Miss: user changed sentence — cancel stale speculation cleanly!
        slot.cancel()
        return None

    def clear_session(self, session_id: str) -> None:
        lid = self._loop_id()
        slot = self._slots.pop((lid, session_id), None)
        if slot is not None:
            slot.cancel()
        for rkey in [k for k in self._rolling if k[0] == lid and k[1] == session_id]:
            self._rolling.pop(rkey, None)

    def shutdown(self) -> None:
        for slot in list(self._slots.values()):
            slot.cancel()
        self._slots.clear()
        self._rolling.clear()


speculator = SpeculatorRegistry()
