import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.rewards import award, distinct_turns, equip, get_rewards, summary
from app.models.entities import SimulationSession, User


def earn(profile, score, *, branch=False, turn_count=2):
    session = SimulationSession(is_practice_branch=branch)
    return award(profile, session, turn_count, {"methodology_scorecard": {"overall_score": score}})


def test_score_milestones_and_records():
    profile = {"unrelated": "preserved"}
    assert earn(profile, 79)["points"] == 79
    assert earn(profile, 80)["points"] == 105
    receipt = earn(profile, 80)
    assert receipt["points"] == 95
    assert receipt["level_up"] and receipt["level"] == 2
    assert summary(profile)["balance"] == 279
    assert profile["unrelated"] == "preserved"


def test_ineligible_calls_and_invalid_scores():
    profile = {}
    for invalid in (None, True, -1, 101, "99", float("nan")):
        assert earn(profile, invalid)["points"] == 0
    assert earn(profile, 100, branch=True)["points"] == 0
    assert earn(profile, 100, turn_count=0)["points"] == 0
    assert summary(profile)["calls"] == 0


@pytest.mark.asyncio
async def test_concurrent_spending_is_serialized_and_account_scoped(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path.as_posix()}/wallet.db")
    async with engine.begin() as conn:
        await conn.run_sync(User.__table__.create)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    profile = {}
    earn(profile, 85)
    async with sessions() as db:
        db.add_all([User(id="owner", skill_profile_json=profile), User(id="other")])
        await db.commit()

    async def buy(key, uid="owner"):
        async with sessions() as db:
            return await equip(key, await db.get(User, uid), db)

    try:
        first, second = await asyncio.gather(buy("mint"), buy("mint"))
        assert first["balance"] == second["balance"] == 40
        assert (await buy("ocean"))["active"] == "ocean"
        assert (await buy("mint"))["balance"] == 40
        for key, uid, status in [("sunset", "owner", 409), ("mint", "other", 409), ("fake", "owner", 404)]:
            with pytest.raises(HTTPException) as error:
                await buy(key, uid)
            assert error.value.status_code == status
        async with sessions() as db:
            assert (await get_rewards(await db.get(User, "owner")))["earned"] == 100
            assert (await get_rewards(await db.get(User, "other")))["balance"] == 0
    finally:
        await engine.dispose()


def test_active_challenge_requires_evidence_and_pays_once():
    profile = {}
    stage = {"key": "discovery_spin", "score": 90, "evidence_turn_indices": []}
    report = {"methodology_scorecard": {"overall_score": 65, "stages": [stage]}}
    def play():
        return award(profile, SimulationSession(is_practice_branch=False), 2, report)
    assert play()["challenge"]["wins"] == 0
    stage["evidence_turn_indices"] = [1]
    stage["score"] = 47
    assert play()["challenge"]["wins"] == 0
    stage["score"] = 48
    assert [play()["points"] for _ in range(5)] == [65, 65, 85, 65, 65]
    assert summary(profile)["wins"]["ocean"] == 3
    assert len(summary(profile)["recent"]) == 6


def test_repeated_opening_is_short_and_cannot_set_a_record():
    from types import SimpleNamespace
    turns = [SimpleNamespace(speaker="trainee", transcript=t) for t in (" HELLO! ", "hello", " ... ")]
    turns.append(SimpleNamespace(speaker="customer", transcript="Hi"))
    assert distinct_turns(turns) == 1
    turns.append(SimpleNamespace(speaker="trainee", transcript="आपका बजट क्या है?"))
    assert distinct_turns(turns) == 2
    profile = {}
    assert earn(profile, 90, turn_count=1)["points"] == 9
    assert summary(profile).get("best") is None
    assert earn(profile, 72)["points"] == 72
