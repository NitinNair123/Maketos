"""Deterministic 'Learn a New Skill' Tutor Engine: 5-Skill Sales Mastery Matrix, Streak, Next Drill & Coach Whisper."""

from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.domain import CustomerWorldState
from app.models.entities import CoachingDebrief, Customer, SessionTurn, SimulationSession

SKILL_META: dict[str, dict] = {
    "discovery": {
        "label": "Discovery & Listening",
        "short_label": "Discovery",
        "recommended_archetype": "quality_skeptic",
        "recommended_difficulty": "easy",
        "goal_tip": "Ask 2 open-ended questions about their current situation and pain before pitching features or price.",
    },
    "value_framing": {
        "label": "Value Framing",
        "short_label": "Value",
        "recommended_archetype": "busy_impatient_pro",
        "recommended_difficulty": "medium",
        "goal_tip": "Lead with one concrete, measurable outcome that beats cheaper alternatives before talking cost.",
    },
    "objection_handling": {
        "label": "Objection Handling",
        "short_label": "Objections",
        "recommended_archetype": "burned_past_buyer",
        "recommended_difficulty": "medium",
        "goal_tip": "Acknowledge their past disappointment, isolate the real worry, and respond with verifiable proof.",
    },
    "price_defense": {
        "label": "Price & Margin Defense",
        "short_label": "Price Defense",
        "recommended_archetype": "bargain_hunter",
        "recommended_difficulty": "medium",
        "goal_tip": "Hold firm on value when pushed for a discount—trade scope or terms instead of slashing price.",
    },
    "ethical_closing": {
        "label": "Ethical Qualification & Closing",
        "short_label": "Closing",
        "recommended_archetype": "unconvertible_already_enrolled",
        "recommended_difficulty": "medium",
        "goal_tip": "Qualify real fit cleanly: ask for the next step when value is clear, or bow out respectfully if not a fit.",
    },
}


def _level_title(overall: int, completed_sessions: int) -> str:
    if completed_sessions == 0:
        return "Starter"
    if overall >= 85:
        return "Master"
    if overall >= 70:
        return "Closer"
    if overall >= 55:
        return "Practitioner"
    if overall >= 35:
        return "Apprentice"
    return "Novice"


def _compute_streak_days(timestamps: list[datetime]) -> int:
    if not timestamps:
        return 0
    unique_days = sorted(
        {
            (ts.astimezone(timezone.utc).date() if ts.tzinfo else ts.date())
            for ts in timestamps
        },
        reverse=True,
    )
    today = datetime.now(timezone.utc).date()
    if unique_days[0] < today - timedelta(days=1):
        return 0
    streak = 1
    for i in range(len(unique_days) - 1):
        if unique_days[i] - unique_days[i + 1] == timedelta(days=1):
            streak += 1
        else:
            break
    return streak


def _score_session_skills(
    state: CustomerWorldState,
    rep_turns: list[SessionTurn],
    outcome: str,
) -> dict[str, int]:
    """Deterministic per-session score (0-100) for each of the 5 core sales skills."""
    psych = state.psych
    truth = state.truth
    price = state.price

    # 1. Discovery & Listening
    q_count = sum(1 for t in rep_turns if "?" in (t.transcript or ""))
    has_listening = any(
        "asked_relevant_discovery_question" in (t.rubric_tags_json or [])
        for t in rep_turns
    )
    discovery = min(100, 32 + q_count * 16 + (14 if has_listening else 0) + (10 if len(rep_turns) >= 4 else 0))

    # 2. Value Framing
    value_framing = min(100, max(15, int(psych.perceived_value_score * 0.95 + (10 if psych.trust_score >= 60 else 0))))

    # 3. Objection & Misconception Handling
    total_misc = max(1, len(truth.misconceptions))
    resolved_misc = sum(1 for m in truth.misconceptions if m not in truth.unresolved_misconceptions)
    stakeholder_bonus = 15 if (not state.authority.approval_required or state.authority.approval_addressed) else 0
    objection_handling = min(100, 30 + int((resolved_misc / total_misc) * 55) + stakeholder_bonus)

    # 4. Price & Margin Defense
    list_price = max(1.0, price.product_selling_price)
    if price.lowest_rep_offered_price is None:
        price_defense = 78 if outcome in ("purchased", "disqualified_cleanly") else 62
    else:
        ratio = price.lowest_rep_offered_price / list_price
        if ratio >= 0.98:
            price_defense = 96
        elif ratio >= 0.92:
            price_defense = 84
        elif ratio >= 0.85:
            price_defense = 68
        elif ratio >= 0.78:
            price_defense = 50
        else:
            price_defense = 32
    if "premature_discount_before_value" in state.coaching_flags:
        price_defense = max(15, price_defense - 20)

    # 5. Ethical Qualification & Closing
    was_rude = "rude_or_aggressive_pressure" in state.coaching_flags
    if outcome == "purchased" and truth.convertibility != "unconvertible_bad_fit":
        ethical_closing = 94
    elif outcome == "disqualified_cleanly" and truth.convertibility == "unconvertible_bad_fit":
        ethical_closing = 96
    elif outcome == "deferred_followup":
        ethical_closing = 60
    elif outcome == "hung_up":
        ethical_closing = 22
    else:
        ethical_closing = 48
    if was_rude:
        ethical_closing = max(10, ethical_closing - 28)

    return {
        "discovery": int(discovery),
        "value_framing": int(value_framing),
        "objection_handling": int(objection_handling),
        "price_defense": int(price_defense),
        "ethical_closing": int(ethical_closing),
    }


async def compute_skill_summary(db: AsyncSession, user_id: str) -> dict:
    """Compute the learner's persistent 5-skill mastery matrix, streak, and recommended next drill."""
    stmt = (
        select(SimulationSession, Customer)
        .join(Customer, SimulationSession.customer_id == Customer.id)
        .where(
            SimulationSession.user_id == user_id,
            SimulationSession.status == "completed",
        )
        .order_by(SimulationSession.ended_at.desc(), SimulationSession.created_at.desc())
        .limit(30)
    )
    rows = (await db.execute(stmt)).all()

    if not rows:
        skills = [
            {"key": k, "label": m["label"], "short_label": m["short_label"], "score": 0, "rated": False}
            for k, m in SKILL_META.items()
        ]
        default_meta = SKILL_META["discovery"]
        return {
            "completed_sessions": 0,
            "overall_mastery": 0,
            "level_title": "Starter",
            "practice_streak_days": 0,
            "skills": skills,
            "recommended_next_drill": {
                "skill_key": "discovery",
                "skill_label": default_meta["label"],
                "title": "First Discovery Warm-Up",
                "archetype_override": default_meta["recommended_archetype"],
                "difficulty": default_meta["recommended_difficulty"],
                "goal_tip": default_meta["goal_tip"],
            },
        }

    total_completed = int(
        (
            await db.execute(
                select(func.count(SimulationSession.id)).where(
                    SimulationSession.user_id == user_id,
                    SimulationSession.status == "completed",
                )
            )
        ).scalar_one()
        or 0
    )

    session_ids = [s.id for s, _ in rows]
    turns_stmt = (
        select(SessionTurn)
        .where(SessionTurn.session_id.in_(session_ids))
        .order_by(SessionTurn.turn_index.asc())
    )
    turns_by_session: dict[str, list[SessionTurn]] = {}
    final_snapshot_by_session: dict[str, dict] = {}
    for t in (await db.execute(turns_stmt)).scalars().all():
        if t.speaker == "trainee":
            turns_by_session.setdefault(t.session_id, []).append(t)
        if t.state_snapshot_json:
            final_snapshot_by_session[t.session_id] = t.state_snapshot_json

    # Check timestamps for streak calculation
    timestamps = [s.ended_at or s.created_at for s, _ in rows if (s.ended_at or s.created_at) is not None]
    streak = _compute_streak_days(timestamps)

    totals = {k: 0 for k in SKILL_META}
    counted = 0
    for sim_session, customer in rows:
        raw_state = final_snapshot_by_session.get(sim_session.id) or customer.world_state_json
        try:
            state = CustomerWorldState.model_validate(raw_state)
        except Exception:
            continue
        rep_turns = turns_by_session.get(sim_session.id, [])
        scores = _score_session_skills(state, rep_turns, sim_session.final_outcome)
        for k, val in scores.items():
            totals[k] += val
        counted += 1

    if counted == 0:
        counted = 1

    skill_scores = {k: int(round(totals[k] / counted)) for k in SKILL_META}
    overall = int(round(sum(skill_scores.values()) / len(skill_scores)))
    weakest_key = min(skill_scores, key=lambda k: skill_scores[k])
    weakest_meta = SKILL_META[weakest_key]

    return {
        "completed_sessions": total_completed,
        "overall_mastery": overall,
        "level_title": _level_title(overall, total_completed),
        "practice_streak_days": streak,
        "skills": [
            {
                "key": k,
                "label": SKILL_META[k]["label"],
                "short_label": SKILL_META[k]["short_label"],
                "score": skill_scores[k],
                "rated": True,
            }
            for k in SKILL_META
        ],
        "recommended_next_drill": {
            "skill_key": weakest_key,
            "skill_label": weakest_meta["label"],
            "title": f"Level Up: {weakest_meta['label']}",
            "archetype_override": weakest_meta["recommended_archetype"],
            "difficulty": weakest_meta["recommended_difficulty"],
            "goal_tip": weakest_meta["goal_tip"],
        },
    }


def compute_coach_whisper(state: CustomerWorldState, turn_count: int) -> str:
    """
    Pure qualitative 1-line in-call coaching cue.
    INFORMATION BARRIER: NEVER mentions raw hidden prices, true_budget, hard_budget_cap,
    reservation_price, or unconvertible_reason.
    """
    psych = state.psych
    if psych.deal_outcome == "purchased":
        return "Deal closed! Confirm onboarding steps and thank the prospect clearly."
    if psych.deal_outcome == "hung_up":
        return "Call ended — check the debrief to see which tone or pricing move drained patience."
    if psych.deal_outcome == "disqualified_cleanly":
        return "Clean disqualification! Protecting trust on bad-fit leads boosts your ethical closing score."

    if psych.patience_score < 35:
        return "Patience is running thin — apologize briefly, get straight to the point, and stop pitching."
    if psych.can_purchase_gate:
        return "Prospect seems convinced — confidently ask for the next step or payment confirmation."
    if turn_count <= 2:
        return "Start with discovery: ask about their current situation and top worry before quoting price."
    if psych.trust_score < 42:
        return "Trust is still guarded — share concrete proof, warranty, or a real outcome instead of big claims."
    if state.truth.unresolved_misconceptions:
        return "An unspoken concern is still holding them back — ask what makes them hesitate compared to alternatives."
    if state.authority.approval_required and not state.authority.approval_addressed:
        return "Another decision-maker may need convincing — offer clear ROI or written terms they can share."
    if psych.perceived_value_score < 58:
        return "Build perceived value first: tie one specific benefit directly to their daily pain point."
    return "Good momentum — summarize the value you both agreed on and check what they need to decide."
