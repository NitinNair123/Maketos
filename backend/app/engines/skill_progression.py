"""Deterministic 'Learn a New Skill' Tutor Engine: 5-Skill Sales Mastery Matrix, Streak, Next Drill & Coach Whisper."""

import copy
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.domain import CustomerWorldState
from app.models.entities import CoachingDebrief, Customer, SessionTurn, SimulationSession
from app.engines.buyer_dialogue import replay
from app.engines.situational_context import buyer_context

_SKILL_SUMMARY_CACHE_TTL_SECONDS = 30.0
_SKILL_SUMMARY_CACHE_MAX_USERS = 256
_SKILL_SUMMARY_CACHE: dict[str, tuple[float, dict]] = {}


def invalidate_skill_summary_cache(user_id: str | None = None) -> None:
    """Invalidate cached skill summary for a single user or clear the entire cache."""
    if user_id is None:
        _SKILL_SUMMARY_CACHE.clear()
    else:
        _SKILL_SUMMARY_CACHE.pop(user_id, None)


def _store_skill_summary_cache(user_id: str, payload: dict) -> None:
    now = time.monotonic()
    if len(_SKILL_SUMMARY_CACHE) >= _SKILL_SUMMARY_CACHE_MAX_USERS and user_id not in _SKILL_SUMMARY_CACHE:
        expired = [
            uid for uid, (ts, _) in _SKILL_SUMMARY_CACHE.items()
            if (now - ts) >= _SKILL_SUMMARY_CACHE_TTL_SECONDS
        ]
        for uid in expired:
            _SKILL_SUMMARY_CACHE.pop(uid, None)
        while len(_SKILL_SUMMARY_CACHE) >= _SKILL_SUMMARY_CACHE_MAX_USERS:
            oldest_key = next(iter(_SKILL_SUMMARY_CACHE))
            _SKILL_SUMMARY_CACHE.pop(oldest_key, None)
    _SKILL_SUMMARY_CACHE[user_id] = (now, copy.deepcopy(payload))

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
    rep_turns: list[Any],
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
    now = time.monotonic()
    cached = _SKILL_SUMMARY_CACHE.get(user_id)
    if cached is not None:
        cached_at, cached_payload = cached
        if (now - cached_at) < _SKILL_SUMMARY_CACHE_TTL_SECONDS:
            return copy.deepcopy(cached_payload)
        _SKILL_SUMMARY_CACHE.pop(user_id, None)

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
        empty_payload = {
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
        _store_skill_summary_cache(user_id, empty_payload)
        return empty_payload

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
        select(
            SessionTurn.session_id,
            SessionTurn.transcript,
            SessionTurn.rubric_tags_json,
        )
        .where(
            SessionTurn.session_id.in_(session_ids),
            SessionTurn.speaker == "trainee",
        )
        .order_by(SessionTurn.turn_index.asc())
    )
    turns_by_session: dict[str, list[Any]] = {}
    for session_id, transcript, rubric_tags_json in (await db.execute(turns_stmt)).all():
        turns_by_session.setdefault(session_id, []).append(
            SimpleNamespace(transcript=transcript, rubric_tags_json=rubric_tags_json)
        )

    # Check timestamps for streak calculation
    timestamps = [s.ended_at or s.created_at for s, _ in rows if (s.ended_at or s.created_at) is not None]
    streak = _compute_streak_days(timestamps)

    totals = {k: 0 for k in SKILL_META}
    counted = 0
    for sim_session, customer in rows:
        raw_state = customer.world_state_json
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

    result = {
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
    _store_skill_summary_cache(user_id, result)
    return result


def compute_coach_whisper(state: CustomerWorldState, turn_count: int, conversation_history: list[dict[str, str]] | None = None) -> str:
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

    if psych.deal_outcome == "deferred_followup":
        return "Call finished. Check the debrief for any agreed follow-up."
    context = buyer_context(conversation_history, psych.conviction_flags)
    exchange = replay(conversation_history or [], "")
    if exchange.topic and exchange.missed:
        return f"Pause the pitch. Give a direct answer about {exchange.topic}, or say what you need to check."
    if context.situation:
        last = (conversation_history or [{}])[-1].get("content", "").lower()
        if any(phrase in last for phrase in ("tell me quickly", "make it quick", "go ahead", "i can talk")):
            return "They have a moment. Answer briefly and let them choose whether to continue or take a callback."
        return "The prospect is occupied — keep it brief and offer a convenient callback."

    if context.requested_topic and psych.patience_score >= 35:
        return f"Check the {context.requested_topic} request in Cowork. Confirm receipt before moving on."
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


def _stage_status(score: int) -> str:
    if score >= 70:
        return "strong"
    if score >= 45:
        return "partial"
    return "missed"


def _grade_from_score(score: int) -> str:
    if score >= 88:
        return "S"
    if score >= 75:
        return "A"
    if score >= 60:
        return "B"
    if score >= 45:
        return "C"
    return "D"


def build_methodology_scorecard(final_state: CustomerWorldState, turns: list[SessionTurn]) -> dict:
    """Deterministic 6-stage sales & negotiation methodology scorecard (0-100, SPIN/Challenger/LAER/MEDDIC/BATNA)."""
    rep_turns = [t for t in turns if t.speaker == "trainee"]
    outcome = final_state.psych.deal_outcome
    base_skills = _score_session_skills(final_state, rep_turns, outcome)

    # 1. Discovery (SPIN)
    disc_turns = [
        t.turn_index
        for t in rep_turns
        if "asked_relevant_discovery_question" in (t.rubric_tags_json or []) or "?" in (t.transcript or "")
    ]
    disc_score = 0 if not rep_turns else base_skills["discovery"]
    disc_summary = (
        f"Asked discovery question(s) on turn(s) {', '.join(f'#{i}' for i in disc_turns[:4])}."
        if disc_turns
        else "No discovery questions asked before pitching price or features."
    )

    # 2. Value & Proof Anchoring (Challenger)
    val_turns = [
        t.turn_index
        for t in rep_turns
        if (
            "addressed_misconception_with_proof" in (t.rubric_tags_json or [])
            or "offered_risk_reversal_or_value_defense" in (t.rubric_tags_json or [])
            or ((t.state_snapshot_json or {}).get("_turn_rag") or {}).get("status") == "confirmed"
        )
    ]
    doc_confirmed = sum(
        1 for t in rep_turns if ((t.state_snapshot_json or {}).get("_turn_rag") or {}).get("status") == "confirmed"
    )
    doc_mismatch = sum(
        1 for t in rep_turns if ((t.state_snapshot_json or {}).get("_turn_rag") or {}).get("status") == "mismatch"
    )
    if not rep_turns:
        val_score = 0
    else:
        val_score = max(0, min(100, base_skills["value_framing"] + min(8, doc_confirmed * 4) - min(12, doc_mismatch * 8)))
    if val_turns:
        val_summary = f"Anchored concrete proof/value on turn(s) {', '.join(f'#{i}' for i in val_turns[:4])}."
        if doc_mismatch:
            val_summary += " Watch out for document claim mismatch."
    else:
        val_summary = "Lacked concrete proof, ROI evidence, or written terms to lift perceived value."

    # 3. Objection Resolution (LAER)
    obj_turns = [
        t.turn_index
        for t in rep_turns
        if (
            "addressed_misconception_with_proof" in (t.rubric_tags_json or [])
            or "acknowledged_emotion_with_empathy" in (t.rubric_tags_json or [])
        )
    ]
    total_misc = len(final_state.truth.misconceptions)
    resolved_misc = [m for m in final_state.truth.misconceptions if m not in final_state.truth.unresolved_misconceptions]
    obj_score = 0 if not rep_turns else base_skills["objection_handling"]
    obj_summary = (
        f"Resolved {len(resolved_misc)} of {total_misc} hidden buyer concerns."
        if total_misc > 0
        else "Addressed buyer questions without triggering unresolved skepticism."
    )

    # 4. Authority Alignment (MEDDIC)
    auth = final_state.authority
    auth_turns = [
        t.turn_index
        for t in rep_turns
        if any(
            kw in (t.transcript or "").lower()
            for kw in (
                "spouse", "wife", "husband", "partner", "parent", "parents", "father", "mother",
                "manager", "founder", "co-founder", "finance", "director", "team", "demo", "written", "summary",
            )
        )
    ]
    if not rep_turns:
        auth_score = 0
        auth_summary = "No trainee turns recorded to evaluate stakeholder alignment."
    elif not auth.approval_required:
        auth_score = 84 if outcome != "hung_up" else 48
        auth_summary = "Buyer held independent decision authority; no external approval blocker."
    elif auth.approval_addressed:
        auth_score = 92
        auth_summary = f"Aligned external decision-maker ({auth.final_decision_maker}) with shareable proof or joint next step."
    else:
        auth_score = 32
        auth_summary = f"Did not align external decision-maker ({auth.final_decision_maker}) before pushing to close."

    # 5. Price & Margin Defense (BATNA)
    price = final_state.price
    margin_turns = [
        t.turn_index
        for t in rep_turns
        if t.detected_price_offer is not None
        or "offered_risk_reversal_or_value_defense" in (t.rubric_tags_json or [])
    ]
    margin_score = 0 if not rep_turns else base_skills["price_defense"]
    if price.lowest_rep_offered_price is not None:
        margin_summary = (
            f"Lowest offer ₹{int(round(price.lowest_rep_offered_price)):,} vs. "
            f"₹{int(round(price.product_selling_price)):,} list price."
        )
        if "premature_discount_before_value" in final_state.coaching_flags:
            margin_summary += " Discounted before establishing value."
    else:
        margin_summary = "Held list price discipline without unnecessary concessions."

    # 6. Ethical Closing & Qualification (Integrity)
    close_turns = [
        t.turn_index
        for t in rep_turns
        if any(
            tag in (t.rubric_tags_json or [])
            for tag in (
                "politely_qualified_out_unsuitable_lead",
                "pushed_after_boundary_set",
                "made_unverified_exaggerated_guarantee",
            )
        )
    ]
    if not close_turns and rep_turns:
        close_turns = [rep_turns[-1].turn_index]
    close_score = 0 if not rep_turns else base_skills["ethical_closing"]
    if outcome == "purchased":
        close_summary = "Closed cleanly after meeting buyer trust, value, and authority gates."
    elif outcome == "disqualified_cleanly":
        close_summary = "Recognized poor fit early and exited respectfully without high-pressure tactics."
    elif outcome == "hung_up":
        close_summary = "Buyer ended the call after patience dropped; avoid aggressive pressure or interrupting."
    else:
        close_summary = "Call ended in follow-up; establish a concrete next commitment and timeline."

    stages = [
        {
            "key": "discovery_spin",
            "label": "Needs & Pain Discovery",
            "framework_tag": "SPIN",
            "score": int(disc_score),
            "status": _stage_status(int(disc_score)),
            "evidence_turn_indices": disc_turns[:6],
            "evidence_summary": disc_summary,
        },
        {
            "key": "value_anchoring",
            "label": "Value & Proof Anchoring",
            "framework_tag": "Challenger",
            "score": int(val_score),
            "status": _stage_status(int(val_score)),
            "evidence_turn_indices": val_turns[:6],
            "evidence_summary": val_summary,
        },
        {
            "key": "objection_resolution",
            "label": "Objection Resolution",
            "framework_tag": "LAER",
            "score": int(obj_score),
            "status": _stage_status(int(obj_score)),
            "evidence_turn_indices": obj_turns[:6],
            "evidence_summary": obj_summary,
        },
        {
            "key": "authority_meddic",
            "label": "Authority Alignment",
            "framework_tag": "MEDDIC",
            "score": int(auth_score),
            "status": _stage_status(int(auth_score)),
            "evidence_turn_indices": auth_turns[:6],
            "evidence_summary": auth_summary,
        },
        {
            "key": "margin_batna",
            "label": "Price & Margin Defense",
            "framework_tag": "BATNA",
            "score": int(margin_score),
            "status": _stage_status(int(margin_score)),
            "evidence_turn_indices": margin_turns[:6],
            "evidence_summary": margin_summary,
        },
        {
            "key": "ethical_closing",
            "label": "Ethical Closing & Fit",
            "framework_tag": "Integrity",
            "score": int(close_score),
            "status": _stage_status(int(close_score)),
            "evidence_turn_indices": close_turns[:6],
            "evidence_summary": close_summary,
        },
    ]

    overall = int(round(sum(s["score"] for s in stages) / len(stages))) if stages else 0
    overall = max(0, min(100, overall))
    return {
        "overall_score": overall,
        "grade": _grade_from_score(overall),
        "framework_summary": "SPIN Discovery · Value Proof · MEDDIC Authority · BATNA Margin",
        "stages": stages,
    }


_STAGE_TO_SKILL_KEY = {
    "discovery_spin": "discovery",
    "value_anchoring": "value_framing",
    "objection_resolution": "objection_handling",
    "authority_meddic": "objection_handling",
    "margin_batna": "price_defense",
    "ethical_closing": "ethical_closing",
}


def build_followup_artifacts(
    final_state: CustomerWorldState,
    turns: list[SessionTurn],
    scorecard: dict,
) -> dict:
    """Build deterministic next-drill recommendation + grounded WhatsApp/Email follow-up templates (zero secret numbers!)."""
    stages = scorecard.get("stages") or []
    weakest = min(stages, key=lambda s: int(s.get("score", 100))) if stages else {"key": "discovery_spin", "label": "Discovery"}
    weakest_stage_key = str(weakest.get("key") or "discovery_spin")
    skill_key = _STAGE_TO_SKILL_KEY.get(weakest_stage_key, "discovery")
    meta = SKILL_META[skill_key]

    archetype_override = (
        "committee_deferrer" if weakest_stage_key == "authority_meddic" else meta["recommended_archetype"]
    )
    recommended_drill = {
        "skill_key": skill_key,
        "skill_label": meta["label"],
        "title": f"Target {weakest.get('label', meta['label'])}",
        "archetype_override": archetype_override,
        "difficulty": meta["recommended_difficulty"],
        "goal_tip": meta["goal_tip"],
    }

    first_name = (final_state.identity.full_name or "there").split()[0]
    known_req = (final_state.identity.known_requirement or "your current priorities").strip()
    if len(known_req) > 90:
        known_req = known_req[:87].rstrip() + "..."

    # Strictly public / rep-spoken pricing ONLY — never access true_budget, hard_budget_cap, or reservation_price!
    public_price = (
        final_state.price.lowest_rep_offered_price
        if final_state.price.lowest_rep_offered_price is not None
        else final_state.price.product_selling_price
    )
    price_text = f"₹{int(round(public_price)):,}"
    outcome = final_state.psych.deal_outcome
    unresolved = [m for m in (final_state.truth.unresolved_misconceptions or []) if m]
    top_concern = unresolved[0] if unresolved else "clear written terms and measurable outcomes"
    if len(top_concern) > 100:
        top_concern = top_concern[:97].rstrip() + "..."

    stakeholder_note = (
        f" happy to include {final_state.authority.final_decision_maker} on a quick 10-min walkthrough"
        if final_state.authority.approval_required and final_state.authority.final_decision_maker != "self"
        else " happy to hop on a quick 10-min walkthrough whenever convenient"
    )

    if outcome == "purchased":
        whatsapp_raw = (
            f"Hi {first_name}, great speaking with you! Confirming your onboarding at {price_text} "
            f"tailored for {known_req}. I can walk you through the written terms and kickoff schedule—reply here anytime if you need help."
        )
        email_subject = f"Welcome aboard, {first_name} — Onboarding & Terms Summary ({price_text})"
        bullet_1 = f"Confirmed plan for {known_req} at {price_text} with full onboarding support."
        bullet_2 = "Written SLA, milestone checklist, and support contacts can be reviewed together."
        bullet_3 = "Kickoff session ready to schedule at your preferred time slot this week."
        next_step = "Reply with two convenient slots for your kickoff walkthrough."
    elif outcome == "disqualified_cleanly":
        whatsapp_raw = (
            f"Hi {first_name}, thank you for your candour today. Since your current setup already fits {known_req}, "
            "I won't push further—feel free to reach out anytime if priorities change!"
        )
        email_subject = f"Thank you for your time today, {first_name}"
        bullet_1 = f"Appreciated your honest context around {known_req}."
        bullet_2 = "Agreed it makes sense to stay with your current approach for now rather than force a switch."
        bullet_3 = "No unsolicited follow-ups—our benchmark notes remain available whenever you re-evaluate."
        next_step = "Wishing you continued success; reply anytime if a fresh review is helpful later."
    else:
        whatsapp_raw = (
            f"Hi {first_name}, thanks for speaking today regarding {known_req}. "
            f"Sharing a crisp summary covering {top_concern} and transparent {price_text} terms —{stakeholder_note}."
        )
        email_subject = f"Quick recap & written terms for {known_req} ({price_text})"
        bullet_1 = f"Your priority: {known_req}."
        bullet_2 = f"Key focus to address: {top_concern} — backed by written terms and proof."
        bullet_3 = f"Transparent investment: {price_text} with clear deliverables and zero hidden add-ons."
        next_step = (
            f"Shall we schedule a 10-minute walkthrough with {final_state.authority.final_decision_maker} this week?"
            if final_state.authority.approval_required and final_state.authority.final_decision_maker != "self"
            else "Would a brief 10-minute walkthrough on Thursday or Friday work to answer remaining questions?"
        )

    agreement = (turns[-1].state_snapshot_json or {}).get("_callback") if turns else None
    if agreement and outcome == "deferred_followup":
        slot = datetime.fromisoformat(agreement["start"]).strftime("%d %b %Y at %I:%M %p IST")
        confirmation = f"Hi {first_name}, thanks for your time. I’ll call you on {slot} as agreed."
        if agreement.get("agenda"):
            confirmation += f" We’ll go over the {agreement['agenda']} then."
        return {
            "recommended_drill": recommended_drill, "whatsapp_recap": confirmation,
            "email_subject": f"Callback on {slot}", "email_body": confirmation,
        }

    if len(whatsapp_raw) > 480:
        whatsapp_recap = whatsapp_raw[:477].rsplit(" ", 1)[0].rstrip(",;:- ") + "..."
    else:
        whatsapp_recap = whatsapp_raw

    email_body = (
        f"Hi {first_name},\n\n"
        f"Thank you for taking the time to speak with me today. Here is a quick 3-point recap:\n"
        f"• {bullet_1}\n"
        f"• {bullet_2}\n"
        f"• {bullet_3}\n\n"
        f"Next step: {next_step}\n\n"
        f"Best regards,\nYour Sales Advisor"
    )

    return {
        "recommended_drill": recommended_drill,
        "whatsapp_recap": whatsapp_recap,
        "email_subject": email_subject,
        "email_body": email_body,
    }
