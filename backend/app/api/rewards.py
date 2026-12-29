"""Account-local, nonmonetary gaming & retention engine.

Includes:
- Named ranked tiers (derived from lifetime points; spending never lowers rank)
- Daily practice streaks with multipliers and auto-consumed Streak Freeze shields
- 3 daily quests with live progress and idempotent 1-click claim rewards
- Power-up shop (Streak Freeze Shield & High-Stakes 2x Boost)
- 6 unlockable player cards with 3-win skill challenges
- Privacy-safe same-org weekly & lifetime leaderboard (no scores/transcripts exposed)
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import coaching_eligible, get_current_user
from app.database import get_db
from app.models.entities import SimulationSession, User

router = APIRouter(prefix="/api/rewards", tags=["rewards"])


@dataclass(frozen=True)
class Card:
    title: str
    price: int
    stage: str
    goal: str
    target: int
    buyer: str
    difficulty: str
    bonus: int


@dataclass(frozen=True)
class ShopItem:
    key: str
    title: str
    price: int
    max_owned: int
    description: str


@dataclass(frozen=True)
class QuestDef:
    key: str
    title: str
    target: int
    reward: int


CARDS = {
    "ocean": Card("Rising star", 0, "discovery_spin", "Ask about a buyer’s needs", 48,
                  "quality_skeptic", "easy", 20),
    "mint": Card("Proof builder", 60, "value_anchoring", "Show proof of value", 60,
                 "busy_impatient_pro", "medium", 30),
    "sunset": Card("Deal maker", 150, "margin_batna", "Quote a price and defend your margin", 80,
                   "bargain_hunter", "hard", 50),
    "cosmos": Card("Orbit legend", 350, "objection_resolution", "Resolve an objection with empathy or proof", 80,
                   "burned_past_buyer", "hard", 80),
    "apex": Card("Apex closer", 650, "closing_commitment", "Earn a firm close or booked next step", 82,
                 "cfo_finance_buyer", "hard", 120),
    "titan": Card("Titan rainmaker", 1200, "margin_batna", "Defend full value against a hard skeptic", 88,
                  "bargain_hunter", "hard", 200),
}

RANKS: list[tuple[int, str, str]] = [
    (0, "Bronze Caller", "bronze"),
    (250, "Silver Closer", "silver"),
    (700, "Gold Negotiator", "gold"),
    (1500, "Platinum Rainmaker", "platinum"),
    (3000, "Diamond Executive", "diamond"),
    (5500, "Master Closer", "master"),
]

SHOP_ITEMS: dict[str, ShopItem] = {
    "streak_freeze": ShopItem(
        "streak_freeze",
        "Streak Freeze Shield",
        80,
        3,
        "Automatically saves your streak if you miss 1 day of practice.",
    ),
    "double_boost": ShopItem(
        "double_boost",
        "2× High-Stakes Boost",
        120,
        3,
        "Arm before a call: doubles technique points if you score 70+. Consumed either way.",
    ),
}

DAILY_QUESTS: list[QuestDef] = [
    QuestDef("daily_2_calls", "Complete 2 qualifying calls today", 2, 40),
    QuestDef("daily_score_75", "Score 75+ on a qualifying call today", 1, 50),
    QuestDef("daily_outcome", "Close a deal or lock a follow-up today", 1, 45),
]

WINS = 3
LEVEL_SIZE = 250


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _iso_week(d: date | None = None) -> str:
    ref = d or _today()
    iso = ref.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def rank_for(earned: int) -> dict:
    current_idx = 0
    for idx, (threshold, _, _) in enumerate(RANKS):
        if earned >= threshold:
            current_idx = idx
    base_at, name, tier = RANKS[current_idx]
    if current_idx + 1 < len(RANKS):
        next_at, next_name, _ = RANKS[current_idx + 1]
        span = max(1, next_at - base_at)
        pct = min(100, round(100 * (earned - base_at) / span))
    else:
        next_at, next_name, pct = None, None, 100
    return {
        "name": name,
        "tier": tier,
        "base_at": base_at,
        "next_name": next_name,
        "next_at": next_at,
        "progress_pct": pct,
    }


def streak_multiplier(streak_days: int) -> float:
    if streak_days >= 14:
        return 1.50
    if streak_days >= 7:
        return 1.35
    if streak_days >= 4:
        return 1.20
    if streak_days >= 2:
        return 1.10
    return 1.00


def _daily_bucket(state: dict, today_str: str) -> dict:
    cur = state.get("daily") or {}
    if cur.get("date") != today_str:
        return {"date": today_str, "progress": {}, "claimed": []}
    return {
        "date": today_str,
        "progress": dict(cur.get("progress") or {}),
        "claimed": list(cur.get("claimed") or []),
    }


def _serialize_quests(state: dict, today_str: str) -> list[dict]:
    bucket = _daily_bucket(state, today_str)
    out = []
    for q in DAILY_QUESTS:
        prog = min(q.target, int(bucket["progress"].get(q.key, 0)))
        claimed = q.key in bucket["claimed"]
        out.append({
            "key": q.key,
            "title": q.title,
            "target": q.target,
            "progress": prog,
            "reward": q.reward,
            "completed": prog >= q.target,
            "claimed": claimed,
            "claimable": prog >= q.target and not claimed,
        })
    return out


async def lock_profile(db: AsyncSession, uid: str) -> dict:
    # Acquire a database write lock before reading, including on SQLite where
    # SELECT FOR UPDATE is ignored. Re-read to avoid stale ORM identity maps.
    await db.execute(
        update(User)
        .where(User.id == uid)
        .values(skill_profile_json=User.skill_profile_json)
        .execution_options(synchronize_session=False)
    )
    profile = await db.scalar(select(User.skill_profile_json).where(User.id == uid))
    return dict(profile or {})


def wallet(profile: dict) -> dict:
    return {
        "earned": 0,
        "balance": 0,
        "calls": 0,
        "owned": ["ocean"],
        "active": "ocean",
        "wins": {},
        "recent": [],
        "streak_days": 0,
        "best_streak": 0,
        "last_practice_date": None,
        "streak_freezes": 0,
        "double_boosts": 0,
        "boost_armed": False,
        "daily": {},
        "weekly": {},
        **profile.get("rewards_v1", {}),
    }


def challenge_tip(user: User) -> str | None:
    state = wallet(user.skill_profile_json or {})
    key = state["active"]
    wins = state["wins"].get(key, 0)
    if wins >= WINS:
        return None
    card = CARDS[key]
    boost = " · 2× BOOST ARMED" if state.get("boost_armed") else ""
    return f"{card.title} · {wins}/{WINS} wins · {card.goal} ({card.target}+){boost}"


def distinct_turns(turns) -> int:
    lines = {
        " ".join((t.transcript or "").casefold().split()).strip("!.,?।…")
        for t in turns
        if t.speaker == "trainee"
    }
    return sum(any(ch.isalnum() for ch in line) for line in lines)


def record_event(state: dict, label: str, amount: int) -> None:
    state["recent"] = [{"label": label, "amount": amount}, *state["recent"][:5]]


def _add_weekly(state: dict, points: int, today: date) -> None:
    if points <= 0:
        return
    wk = _iso_week(today)
    weekly = dict(state.get("weekly") or {})
    if weekly.get("week") != wk:
        weekly = {"week": wk, "points": 0}
    weekly["points"] = int(weekly.get("points", 0)) + points
    state["weekly"] = weekly


def award(
    profile: dict,
    session: SimulationSession,
    turn_count: int,
    report: dict,
    *,
    today: date | None = None,
) -> dict:
    ref_day = today or _today()
    today_str = ref_day.isoformat()
    state = wallet(profile)
    score = (report.get("methodology_scorecard") or {}).get("overall_score")
    if session.is_practice_branch:
        return {"points": 0, "reason": "Practice retries keep your original points. Start a fresh call to earn more."}
    if not turn_count:
        return {"points": 0, "reason": "Take a speaking turn to earn points on your next call."}
    if type(score) not in (int, float) or not 0 <= score <= 100:
        return {"points": 0, "reason": "No methodology score was available for this call."}

    # Same rubric regardless of microphone consent, language or voice model.
    score = round(score)
    short_call = turn_count < 2
    best = state.get("best")
    record = not short_call and best is not None and score > best

    freeze_used = False
    boost_triggered = False
    boost_missed = False

    if not short_call:
        last_raw = state.get("last_practice_date")
        if last_raw:
            last_day = date.fromisoformat(last_raw)
            gap = (ref_day - last_day).days
            if gap == 0:
                pass
            elif gap == 1:
                state["streak_days"] = int(state.get("streak_days", 0)) + 1
            elif gap == 2 and int(state.get("streak_freezes", 0)) > 0:
                state["streak_freezes"] = int(state.get("streak_freezes", 0)) - 1
                state["streak_days"] = max(1, int(state.get("streak_days", 0)) + 1)
                freeze_used = True
            elif gap > 1:
                state["streak_days"] = 1
        else:
            state["streak_days"] = 1
        state["last_practice_date"] = today_str
        state["best_streak"] = max(int(state.get("best_streak", 0)), int(state["streak_days"]))

    mult = streak_multiplier(int(state["streak_days"])) if not short_call else 1.0
    base_perf = round(score / 10) if short_call else score
    streak_bonus = round(base_perf * (mult - 1.0)) if (not short_call and mult > 1.0) else 0

    boost_bonus = 0
    if not short_call and state.get("boost_armed"):
        state["boost_armed"] = False
        if int(state.get("double_boosts", 0)) > 0:
            state["double_boosts"] = int(state["double_boosts"]) - 1
        if score >= 70:
            boost_bonus = base_perf
            boost_triggered = True
        else:
            boost_missed = True

    breakdown = {
        "performance": base_perf,
        "milestone": 15 if not short_call and score >= 80 else 0,
        "personal_best": 10 if record else 0,
        "streak_bonus": streak_bonus,
        "boost_bonus": boost_bonus,
    }

    active = state["active"]
    card = CARDS[active]
    stages = report["methodology_scorecard"].get("stages") or []
    stage = next((s for s in stages if s.get("key") == card.stage), {})
    previous = state["wins"].get(active, 0)
    passed = bool(stage.get("evidence_turn_indices")) and stage.get("score", 0) >= card.target
    advanced = not short_call and passed and previous < WINS
    wins = previous + int(advanced)
    state["wins"] = {**state["wins"], active: wins}
    breakdown["challenge"] = card.bonus if advanced and wins == WINS else 0

    if not short_call:
        bucket = _daily_bucket(state, today_str)
        prog = bucket["progress"]
        prog["daily_2_calls"] = int(prog.get("daily_2_calls", 0)) + 1
        if score >= 75:
            prog["daily_score_75"] = int(prog.get("daily_score_75", 0)) + 1
        if getattr(session, "final_outcome", None) in {"purchased", "deferred_followup"}:
            prog["daily_outcome"] = int(prog.get("daily_outcome", 0)) + 1
        state["daily"] = bucket

    points = sum(breakdown.values())
    record_event(state, f"Call {state['calls'] + 1}", points)

    prev_earned = int(state["earned"])
    before_level = prev_earned // LEVEL_SIZE
    before_rank = rank_for(prev_earned)["name"]

    new_earned = prev_earned + points
    state.update(
        earned=new_earned,
        balance=int(state["balance"]) + points,
        calls=int(state["calls"]) + 1,
    )
    _add_weekly(state, points, ref_day)
    if not short_call:
        state["best"] = max(score, best or 0)
    profile["rewards_v1"] = state

    after_rank = rank_for(new_earned)
    claimable = sum(1 for q in _serialize_quests(state, today_str) if q["claimable"])
    return {
        "points": points,
        "breakdown": breakdown,
        "short_call": short_call,
        "streak_days": int(state["streak_days"]),
        "streak_multiplier": mult,
        "freeze_used": freeze_used,
        "boost_triggered": boost_triggered,
        "boost_missed": boost_missed,
        "claimable_quests": claimable,
        "rank": after_rank,
        "rank_up": after_rank["name"] != before_rank,
        "challenge": {
            "title": card.title,
            "goal": card.goal,
            "target": card.target,
            "stage_score": stage.get("score"),
            "advanced": advanced,
            "wins": wins,
            "needed": WINS,
        },
        "level": 1 + new_earned // LEVEL_SIZE,
        "level_up": new_earned // LEVEL_SIZE > before_level,
    }


def summary(profile: dict, *, today: date | None = None) -> dict:
    ref_day = today or _today()
    today_str = ref_day.isoformat()
    state = wallet(profile)
    earned = int(state["earned"])
    wk = state.get("weekly") or {}
    weekly_points = int(wk.get("points", 0)) if wk.get("week") == _iso_week(ref_day) else 0
    return {
        **state,
        "level": 1 + earned // LEVEL_SIZE,
        "level_size": LEVEL_SIZE,
        "rank": rank_for(earned),
        "streak_multiplier": streak_multiplier(int(state["streak_days"])),
        "weekly_points": weekly_points,
        "quests": _serialize_quests(state, today_str),
        "shop": [asdict(item) for item in SHOP_ITEMS.values()],
        "needed": WINS,
        "cards": [{"key": k, **asdict(card)} for k, card in CARDS.items()],
    }


@router.get("")
async def get_rewards(user: User = Depends(get_current_user)):
    return {**summary(user.skill_profile_json or {}), "shared_demo": not coaching_eligible(user)}


@router.post("/cards/{key}")
async def equip(key: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if key not in CARDS:
        raise HTTPException(404, "Unknown reward")
    profile = await lock_profile(db, user.id)
    state = wallet(profile)
    if key not in state["owned"]:
        cost = CARDS[key].price
        if state["balance"] < cost:
            raise HTTPException(409, "Not enough points for this card.")
        state["owned"] = [*state["owned"], key]
        state["balance"] -= cost
        record_event(state, CARDS[key].title, -cost)
    state["active"] = key
    profile["rewards_v1"] = state
    await db.execute(update(User).where(User.id == user.id).values(skill_profile_json=profile))
    await db.commit()
    return {**summary(profile), "shared_demo": not coaching_eligible(user)}


@router.post("/quests/{quest_id}/claim")
async def claim_quest(quest_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    qdef = next((q for q in DAILY_QUESTS if q.key == quest_id), None)
    if not qdef:
        raise HTTPException(404, "Unknown daily quest")
    ref_day = _today()
    today_str = ref_day.isoformat()
    profile = await lock_profile(db, user.id)
    state = wallet(profile)
    bucket = _daily_bucket(state, today_str)
    if qdef.key in bucket["claimed"]:
        raise HTTPException(409, "Quest already claimed today.")
    if int(bucket["progress"].get(qdef.key, 0)) < qdef.target:
        raise HTTPException(409, "Complete the quest goal before claiming.")
    bucket["claimed"].append(qdef.key)
    state["daily"] = bucket
    state["earned"] = int(state["earned"]) + qdef.reward
    state["balance"] = int(state["balance"]) + qdef.reward
    _add_weekly(state, qdef.reward, ref_day)
    record_event(state, f"Quest: {qdef.title}", qdef.reward)
    profile["rewards_v1"] = state
    await db.execute(update(User).where(User.id == user.id).values(skill_profile_json=profile))
    await db.commit()
    return {**summary(profile, today=ref_day), "shared_demo": not coaching_eligible(user), "claimed_reward": qdef.reward}


@router.post("/shop/{item_key}")
async def buy_shop_item(item_key: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    item = SHOP_ITEMS.get(item_key)
    if not item:
        raise HTTPException(404, "Unknown power-up")
    profile = await lock_profile(db, user.id)
    state = wallet(profile)
    inv_field = "streak_freezes" if item_key == "streak_freeze" else "double_boosts"
    owned = int(state.get(inv_field, 0))
    if owned >= item.max_owned:
        raise HTTPException(409, f"You already carry the max ({item.max_owned}).")
    if int(state["balance"]) < item.price:
        raise HTTPException(409, "Not enough points for this power-up.")
    state["balance"] = int(state["balance"]) - item.price
    state[inv_field] = owned + 1
    record_event(state, item.title, -item.price)
    profile["rewards_v1"] = state
    await db.execute(update(User).where(User.id == user.id).values(skill_profile_json=profile))
    await db.commit()
    return {**summary(profile), "shared_demo": not coaching_eligible(user)}


@router.post("/boost/arm")
async def toggle_boost(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    profile = await lock_profile(db, user.id)
    state = wallet(profile)
    if state.get("boost_armed"):
        state["boost_armed"] = False
    else:
        if int(state.get("double_boosts", 0)) <= 0:
            raise HTTPException(409, "Buy a 2× High-Stakes Boost first.")
        state["boost_armed"] = True
    profile["rewards_v1"] = state
    await db.execute(update(User).where(User.id == user.id).values(skill_profile_json=profile))
    await db.commit()
    return {**summary(profile), "shared_demo": not coaching_eligible(user)}


@router.get("/leaderboard")
async def leaderboard(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Privacy-safe same-org leaderboard (names, rank, streak, points only — zero call scores/transcripts)."""
    wk = _iso_week()
    users = (
        await db.scalars(
            select(User).where(User.is_active.is_(True), User.org_id == user.org_id)
        )
    ).all()
    rows = []
    for u in users:
        if not coaching_eligible(u) and u.id != user.id:
            continue
        st = wallet(u.skill_profile_json or {})
        w_obj = st.get("weekly") or {}
        w_pts = int(w_obj.get("points", 0)) if w_obj.get("week") == wk else 0
        earned = int(st["earned"])
        card_key = st.get("active", "ocean")
        rows.append({
            "name": u.display_name,
            "rank": rank_for(earned)["name"],
            "active_card": CARDS.get(card_key, CARDS["ocean"]).title,
            "streak_days": int(st.get("streak_days", 0)),
            "weekly_points": w_pts,
            "earned": earned,
            "is_you": u.id == user.id,
        })
    weekly_top = sorted(rows, key=lambda r: (r["weekly_points"], r["earned"]), reverse=True)[:10]
    alltime_top = sorted(rows, key=lambda r: r["earned"], reverse=True)[:10]
    return {"week": wk, "weekly": weekly_top, "all_time": alltime_top}
