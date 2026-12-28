from datetime import datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.database import Base
from app.engines.fluency import CUES, baseline, instructions, summarize
from app.engines.languages import LANGUAGE_KEYS
from app.models.entities import SimulationSession, CoachingDebrief


@pytest.mark.parametrize("language", LANGUAGE_KEYS)
def test_audio_cues_and_interval_counts(language):
    assert CUES[language] in instructions(language, [16000])
    assert "[1.0]" in instructions(language, [16000])
    part = dict(start_s=0, end_s=30, fillers=1, repetitions=2, restarts=0)
    result = summarize([part, {"limited_voicing": True}, part], language)
    assert (result["language"], result["seconds"], result["per_minute"]) == (language, 60, 6)
    assert result["repetitions"] == 4 and result["drill"]
    assert summarize([{}], language) is None


@pytest.mark.asyncio
async def test_history_is_scoped_and_uses_prior_eligible_calls_only():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    now = datetime(2026, 8, 10)
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        def add(i, score, user="me", language="tamil", seconds=40, consent=True, branch=False):
            s = SimulationSession(id=str(i), user_id=user, product_id="p", customer_id="c",
                                  prompt_version="1", created_at=now-timedelta(days=i),
                                  ended_at=now-timedelta(days=i)+timedelta(minutes=5),
                                  recording_consent_granted=consent, status="completed",
                                  is_practice_branch=branch, channel_type="voice")
            r = dict(status="rated", confidence=score, modulation=50, detector="silero-v6.3",
                     confidence_method="continuity-v1", fluency=dict(language=language, version=1,
                                                                  seconds=seconds, per_minute=i))
            db.add_all([s, CoachingDebrief(session_id=s.id, report_json={"delivery": r})])
            return s, r
        session, current = add(0, 80)
        add(-1, 99)
        add(1, 99, user="other")
        add(2, 99, language="english")
        add(3, 99, seconds=20)
        add(4, 99, consent=False)
        add(5, 99, branch=True)
        add(6, 60)
        add(7, 65)
        await db.commit()
        assert await baseline(db, session, current) == {"calls": 2}
        add(8, 98)
        await db.commit()
        result = await baseline(db, session, current)
        assert result["confidence"] == {"median": 65, "change": 15}
        assert result["per_minute"]["change"] == -7
        for i in range(9, 22):
            add(i, i)
        await db.commit()
        result = await baseline(db, session, current)
        assert result["calls"] == 10 and result["per_minute"]["median"] == 10.5
        assert await baseline(db, session, {"fluency":{"seconds": 5}}) is None
    await engine.dispose()


@pytest.mark.parametrize("language", LANGUAGE_KEYS)
def test_repeated_starts(language):
    from types import SimpleNamespace
    from app.engines.fluency import STARTERS, repeated_starts
    word = STARTERS[language].split()[0]
    def turn(index, text, speaker="trainee", latency=1):
        return SimpleNamespace(turn_index=index, transcript=text, speaker=speaker, stt_latency_ms=latency)
    repeated = f"{word}, {word} {word} speech"
    assert repeated_starts([
        turn(1, repeated), turn(2, repeated, "customer"), turn(3, repeated, latency=0),
        turn(4, "very very good धीरे धीरे"), turn(5, "I would, I would like"),
        turn(6, f"{word}। {word} speech")
    ], language) == [1, 5]
