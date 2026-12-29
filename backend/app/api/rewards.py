"""Account-local, nonmonetary rewards. A call receipt lives in its unique debrief."""
from dataclasses import asdict, dataclass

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


CARDS = {
    "ocean": Card("Rising star", 0, "discovery_spin", "Ask about a buyer’s needs", 48,
                  "quality_skeptic", "easy", 20),
    "mint": Card("Proof builder", 60, "value_anchoring", "Show proof of value", 60,
                 "busy_impatient_pro", "medium", 30),
    "sunset": Card("Deal maker", 150, "margin_batna", "Quote a price and defend your margin", 80,
                   "bargain_hunter", "hard", 50),
    "cosmos": Card("Orbit legend", 350, "objection_resolution", "Resolve an objection with empathy or proof", 80,
                   "burned_past_buyer", "hard", 80),
}
WINS = 3
LEVEL_SIZE = 250


async def lock_profile(db: AsyncSession, uid: str) -> dict:
    # Acquire a database write lock before reading, including on SQLite where
    # SELECT FOR UPDATE is ignored. Re-read to avoid stale ORM identity maps.
    await db.execute(update(User).where(User.id == uid).values(
        skill_profile_json=User.skill_profile_json
    ).execution_options(synchronize_session=False))
    profile = await db.scalar(select(User.skill_profile_json).where(User.id == uid))
    return dict(profile or {})


def wallet(profile: dict) -> dict:
    return {"earned": 0, "balance": 0, "calls": 0, "owned": ["ocean"],
            "active": "ocean", "wins": {}, "recent": [], **profile.get("rewards_v1", {})}


def challenge_tip(user: User) -> str | None:
    state = wallet(user.skill_profile_json or {})
    key = state["active"]
    wins = state["wins"].get(key, 0)
    if wins >= WINS:
        return None
    card = CARDS[key]
    return f"{card.title} · {wins}/{WINS} wins · {card.goal} ({card.target}+)"


def distinct_turns(turns) -> int:
    lines = {" ".join((t.transcript or "").casefold().split()).strip("!.,?।…") for t in turns
             if t.speaker == "trainee"}
    return sum(any(ch.isalnum() for ch in line) for line in lines)


def award(profile: dict, session: SimulationSession, turn_count: int, report: dict) -> dict:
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
    breakdown = {"performance": round(score / 10) if short_call else score,
                 "milestone": 15 if not short_call and score >= 80 else 0,
                 "personal_best": 10 if record else 0}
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
    points = sum(breakdown.values())
    record_event(state, f"Call {state['calls'] + 1}", points)
    before = state["earned"] // LEVEL_SIZE
    state.update(earned=state["earned"] + points, balance=state["balance"] + points,
                 calls=state["calls"] + 1)
    if not short_call:
        state["best"] = max(score, best or 0)
    profile["rewards_v1"] = state
    return {"points": points, "breakdown": breakdown, "short_call": short_call,
            "challenge": {"title": card.title, "goal": card.goal, "target": card.target,
                          "stage_score": stage.get("score"), "advanced": advanced, "wins": wins, "needed": WINS},
            "level": 1 + state["earned"] // LEVEL_SIZE, "level_up": state["earned"] // LEVEL_SIZE > before}


def record_event(state: dict, label: str, amount: int) -> None:
    state["recent"] = [{"label": label, "amount": amount}, *state["recent"][:5]]


def summary(profile: dict) -> dict:
    state = wallet(profile)
    return {**state, "level": 1 + state["earned"] // LEVEL_SIZE, "level_size": LEVEL_SIZE,
            "needed": WINS, "cards": [{"key": k, **asdict(card)} for k, card in CARDS.items()]}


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
    # Use an explicit write even when a stale user instance already had this card equipped.
    await db.execute(update(User).where(User.id == user.id).values(skill_profile_json=profile))
    await db.commit()
    return {**summary(profile), "shared_demo": not coaching_eligible(user)}
