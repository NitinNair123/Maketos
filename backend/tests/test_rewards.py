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


def test_streaks_multiplier_and_freeze_shield():
    from datetime import date

    profile = {}
    d1, d2, d4, d7 = date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 4), date(2026, 12, 7)

    r1 = award(profile, SimulationSession(is_practice_branch=False), 2, {"methodology_scorecard": {"overall_score": 60}}, today=d1)
    assert r1["streak_days"] == 1 and r1["streak_multiplier"] == 1.0 and r1["breakdown"]["streak_bonus"] == 0

    r2 = award(profile, SimulationSession(is_practice_branch=False), 2, {"methodology_scorecard": {"overall_score": 60}}, today=d2)
    assert r2["streak_days"] == 2 and r2["streak_multiplier"] == 1.10 and r2["breakdown"]["streak_bonus"] == 6

    # Give player 1 Streak Freeze shield and skip day 3 (gap=2 days).
    profile["rewards_v1"]["streak_freezes"] = 1
    r4 = award(profile, SimulationSession(is_practice_branch=False), 2, {"methodology_scorecard": {"overall_score": 60}}, today=d4)
    assert r4["freeze_used"] is True and r4["streak_days"] == 3 and profile["rewards_v1"]["streak_freezes"] == 0

    # Skip 2 days without a shield -> streak resets to 1.
    r7 = award(profile, SimulationSession(is_practice_branch=False), 2, {"methodology_scorecard": {"overall_score": 60}}, today=d7)
    assert r7["freeze_used"] is False and r7["streak_days"] == 1


@pytest.mark.asyncio
async def test_quests_shop_boost_and_org_leaderboard(tmp_path):
    from app.api.rewards import buy_shop_item, claim_quest, leaderboard, toggle_boost

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path.as_posix()}/gaming.db")
    async with engine.begin() as conn:
        await conn.run_sync(User.__table__.create)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    # Seed user with 2 qualifying calls & score 78 + purchased -> all 3 daily quests complete!
    p1 = {}
    s1 = SimulationSession(is_practice_branch=False, final_outcome="purchased")
    award(p1, s1, 2, {"methodology_scorecard": {"overall_score": 78}})
    award(p1, s1, 2, {"methodology_scorecard": {"overall_score": 82}})

    async with sessions() as db:
        u1 = User(id="u1", display_name="Nitin", org_id="org1", skill_profile_json=p1)
        u2 = User(id="u2", display_name="Teammate", org_id="org1", skill_profile_json={})
        u_other = User(id="u3", display_name="OtherOrg", org_id="org2", skill_profile_json={"rewards_v1": {"earned": 9999}})
        db.add_all([u1, u2, u_other])
        await db.commit()

        # Claim quest once succeeds, double-claim returns 409.
        res = await claim_quest("daily_2_calls", await db.get(User, "u1"), db)
        assert res["claimed_reward"] == 40
        with pytest.raises(HTTPException) as err:
            await claim_quest("daily_2_calls", await db.get(User, "u1"), db)
        assert err.value.status_code == 409

        # Buy & arm 2x High-Stakes Boost.
        bought = await buy_shop_item("double_boost", await db.get(User, "u1"), db)
        assert bought["double_boosts"] == 1
        armed = await toggle_boost(await db.get(User, "u1"), db)
        assert armed["boost_armed"] is True

        # Score 75 triggers 2x boost bonus; score 50 spends boost with no bonus.
        fresh_u1 = await db.get(User, "u1")
        prof = dict(fresh_u1.skill_profile_json)
        hit = award(prof, s1, 2, {"methodology_scorecard": {"overall_score": 75}})
        assert hit["boost_triggered"] is True and hit["breakdown"]["boost_bonus"] == 75
        assert prof["rewards_v1"]["boost_armed"] is False

        # Re-buy, arm, and miss on score 50.
        fresh_u1.skill_profile_json = prof
        await db.commit()
        await buy_shop_item("double_boost", await db.get(User, "u1"), db)
        await toggle_boost(await db.get(User, "u1"), db)
        prof2 = dict((await db.get(User, "u1")).skill_profile_json)
        miss = award(prof2, s1, 2, {"methodology_scorecard": {"overall_score": 50}})
        assert miss["boost_missed"] is True and miss["breakdown"]["boost_bonus"] == 0

        # Leaderboard stays strictly scoped to org1.
        board = await leaderboard(await db.get(User, "u1"), db)
        names = [r["name"] for r in board["weekly"]]
        assert "Nitin" in names and "Teammate" in names and "OtherOrg" not in names
    await engine.dispose()
