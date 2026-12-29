"""Sales coaching is granted per trainee, independently from administrator rights."""
from collections import Counter
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.rewards import lock_profile, summary as rewards_summary
from app.auth import coaching_eligible, get_current_user, is_admin_user, require_admin
from app.database import get_db
from app.models.entities import CoachAssignment, CoachNote, CoachingDebrief, Customer, SimulationSession, User

router = APIRouter(prefix="/api/team", tags=["coaching"])


class Assignment(BaseModel):
    coach_id: str | None


class Suggestion(BaseModel):
    message: str = Field(min_length=1, max_length=800)


class AssignedDrill(BaseModel):
    skill: str = Field(min_length=2, max_length=60)
    call_type: str = Field(default="cold_call", pattern="^(cold_call|warm_inbound)$")
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    target_score: int = Field(default=75, ge=40, le=100)
    note: str = Field(default="", max_length=300)


class DrillUpdate(BaseModel):
    drill: AssignedDrill | None = None


def eligible(coach, trainee):
    return bool(
        coach
        and trainee
        and coach.id != trainee.id
        and coach.is_active
        and trainee.is_active
        and coaching_eligible(coach)
        and coaching_eligible(trainee)
        and not is_admin_user(trainee)
        and coach.org_id == trainee.org_id
    )


def person(user):
    return {"id": user.id, "name": user.display_name, "username": user.username}


@router.get("/assignments")
async def assignments(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    users = (await db.scalars(select(User).where(User.is_active.is_(True)))).all()
    links = (await db.scalars(select(CoachAssignment))).all()
    return {
        "people": [{**person(u), "admin": is_admin_user(u)} for u in users if coaching_eligible(u)],
        "links": {link.trainee_id: link.coach_id for link in links},
    }


@router.put("/assignments/{trainee_id}")
async def assign(
    trainee_id: str,
    body: Assignment,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    link = await db.get(CoachAssignment, trainee_id)
    if body.coach_id is None:
        if link:
            await db.delete(link)
    else:
        coach = await db.get(User, body.coach_id)
        trainee = await db.get(User, trainee_id)
        if not eligible(coach, trainee):
            raise HTTPException(400, "Select two active, distinct accounts in the same organization.")
        if link:
            link.coach_id = coach.id
        else:
            db.add(CoachAssignment(trainee_id=trainee.id, coach_id=coach.id))
    await db.commit()
    return {"saved": True}


async def assigned(db, coach, trainee_id):
    link = await db.get(CoachAssignment, trainee_id)
    trainee = await db.get(User, trainee_id)
    if not link or link.coach_id != coach.id or not eligible(coach, trainee):
        raise HTTPException(404, "Trainee not assigned")
    return trainee


async def notes(db, trainee_id, coach_id):
    rows = await db.scalars(
        select(CoachNote)
        .where(CoachNote.trainee_id == trainee_id, CoachNote.coach_id == coach_id)
        .order_by(CoachNote.created_at.desc())
        .limit(40)
    )
    return [
        {
            "id": n.id,
            "message": n.message,
            "date": n.created_at.date().isoformat(),
            "acknowledged": n.acknowledged,
        }
        for n in rows
    ]


def _extract_kpis(calls: list[dict], pending_notes: int) -> tuple[dict, list[dict]]:
    methods = [c["method"] for c in calls if isinstance(c.get("method"), (int, float))]
    confs = [c["confidence"] for c in calls if isinstance(c.get("confidence"), (int, float))]
    mods = [c["modulation"] for c in calls if isinstance(c.get("modulation"), (int, float))]
    outcomes = Counter(c.get("outcome") or "unknown" for c in calls)
    languages = Counter(c.get("language") or "english" for c in calls)
    flags = Counter(f for c in calls for f in (c.get("flags") or []))
    total = len(calls)
    kpis = {
        "total_calls": total,
        "avg_method": round(sum(methods) / len(methods), 1) if methods else None,
        "best_method": max(methods) if methods else None,
        "close_rate_pct": round(100 * outcomes.get("purchased", 0) / total, 1) if total else 0.0,
        "followup_rate_pct": round(100 * outcomes.get("deferred_followup", 0) / total, 1) if total else 0.0,
        "avg_confidence": round(sum(confs) / len(confs), 1) if confs else None,
        "avg_modulation": round(sum(mods) / len(mods), 1) if mods else None,
        "pending_notes": pending_notes,
        "outcome_counts": dict(outcomes),
        "language_counts": dict(languages),
    }
    recurring = [{"flag": flag, "count": count} for flag, count in flags.most_common(6)]
    return kpis, recurring


def _weakest_skill(calls: list[dict]) -> dict | None:
    if not calls:
        return None
    skills = calls[0].get("skills") or {}
    if not skills:
        return None
    name, score = min(skills.items(), key=lambda kv: kv[1])
    return {"name": name, "score": score}


@router.get("")
async def overview(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    people = await db.scalars(
        select(User)
        .join(CoachAssignment, User.id == CoachAssignment.trainee_id)
        .where(CoachAssignment.coach_id == user.id)
        .order_by(User.display_name)
    )
    trainees_objs = [t for t in people if eligible(user, t)]
    roster_summary: list[dict] = []

    if trainees_objs:
        trainee_ids = [t.id for t in trainees_objs]
        # Single batched query for recent completed non-branch debriefs (no transcripts/audio).
        rows = await db.execute(
            select(
                SimulationSession.user_id,
                SimulationSession.created_at,
                SimulationSession.final_outcome,
                CoachingDebrief.report_json,
            )
            .join(CoachingDebrief, CoachingDebrief.session_id == SimulationSession.id)
            .where(
                SimulationSession.user_id.in_(trainee_ids),
                SimulationSession.status == "completed",
                SimulationSession.is_practice_branch.is_(False),
            )
            .order_by(SimulationSession.created_at.desc())
        )
        by_user: dict[str, list[dict]] = {tid: [] for tid in trainee_ids}
        for uid, created_at, outcome, report in rows:
            bucket = by_user[uid]
            if len(bucket) >= 20:
                continue
            card = (report or {}).get("methodology_scorecard") or {}
            bucket.append(
                {
                    "date": created_at.date().isoformat(),
                    "outcome": outcome,
                    "method": card.get("overall_score"),
                    "skills": {
                        s["label"]: s["score"]
                        for s in card.get("stages", [])
                        if "label" in s and "score" in s
                    },
                }
            )

        note_rows = await db.execute(
            select(CoachNote.trainee_id)
            .where(
                CoachNote.coach_id == user.id,
                CoachNote.trainee_id.in_(trainee_ids),
                CoachNote.acknowledged.is_(False),
            )
        )
        pending_map = Counter(row[0] for row in note_rows)

        for t in trainees_objs:
            t_calls = by_user[t.id]
            methods = [c["method"] for c in t_calls if isinstance(c.get("method"), (int, float))]
            trend_delta = (methods[0] - methods[1]) if len(methods) > 1 else None
            purchased = sum(1 for c in t_calls if c.get("outcome") == "purchased")
            rew = rewards_summary(t.skill_profile_json or {})
            active_key = rew.get("active")
            active_card = next((c["title"] for c in rew.get("cards", []) if c["key"] == active_key), None)
            roster_summary.append(
                {
                    **person(t),
                    "calls_count": len(t_calls),
                    "avg_method": round(sum(methods) / len(methods), 1) if methods else None,
                    "latest_method": methods[0] if methods else None,
                    "trend_delta": trend_delta,
                    "close_rate_pct": round(100 * purchased / len(t_calls), 1) if t_calls else 0.0,
                    "pending_notes": pending_map.get(t.id, 0),
                    "level": rew["level"],
                    "earned_points": rew["earned"],
                    "active_card": active_card,
                    "weakest_skill": _weakest_skill(t_calls),
                    "assigned_drill": (t.skill_profile_json or {}).get("supervisor_drill"),
                    "last_call_date": t_calls[0]["date"] if t_calls else None,
                }
            )

    result = {
        "trainees": [person(t) for t in trainees_objs],
        "roster_summary": roster_summary,
        "coach": None,
        "notes": [],
        "assigned_drill": (user.skill_profile_json or {}).get("supervisor_drill"),
    }
    link = await db.get(CoachAssignment, user.id)
    coach = await db.get(User, link.coach_id) if link else None
    if eligible(coach, user):
        result.update(coach=person(coach), notes=await notes(db, user.id, coach.id))
    return result


@router.get("/progress/{trainee_id}")
async def progress(trainee_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    trainee = await assigned(db, user, trainee_id)
    rows = await db.execute(
        select(
            SimulationSession.created_at,
            SimulationSession.final_outcome,
            SimulationSession.channel_type,
            Customer.difficulty,
            Customer.world_state_json,
            CoachingDebrief.report_json,
        )
        .join(Customer, Customer.id == SimulationSession.customer_id)
        .join(CoachingDebrief, CoachingDebrief.session_id == SimulationSession.id)
        .where(
            SimulationSession.user_id == trainee.id,
            SimulationSession.status == "completed",
            SimulationSession.is_practice_branch.is_(False),
        )
        .order_by(SimulationSession.created_at.desc())
        .limit(20)
    )
    calls = []
    for date, outcome, channel_type, difficulty, world, report in rows:
        report = report or {}
        world = world or {}
        card = report.get("methodology_scorecard") or {}
        voice = report.get("delivery") or {}
        lang = (
            (voice.get("fluency") or {}).get("language")
            or (world.get("profile") or {}).get("language_mode")
            or (world.get("psych") or {}).get("language_mode")
            or "english"
        )
        calls.append(
            {
                "date": date.date().isoformat(),
                "outcome": outcome,
                "kind": world.get("psych", {}).get("call_type"),
                "language": lang,
                "difficulty": difficulty or "medium",
                "channel_type": channel_type or "voice",
                "combined_score": report.get("combined_score"),
                "flags": list(report.get("coaching_flags") or [])[:6],
                "method": card.get("overall_score"),
                "skills": {
                    s["label"]: s["score"]
                    for s in card.get("stages", [])
                    if "label" in s and "score" in s
                },
                "fluency": voice.get("fluency"),
                "baseline": voice.get("baseline"),
                "sections": voice.get("sections", []),
                "confidence": voice.get("confidence"),
                "modulation": voice.get("modulation"),
            }
        )
    trainee_notes = await notes(db, trainee.id, user.id)
    pending_count = sum(1 for n in trainee_notes if not n["acknowledged"])
    kpis, recurring_flags = _extract_kpis(calls, pending_count)
    return {
        "trainee": person(trainee),
        "calls": calls,
        "notes": trainee_notes,
        "kpis": kpis,
        "recurring_flags": recurring_flags,
        "rewards": rewards_summary(trainee.skill_profile_json or {}),
        "assigned_drill": (trainee.skill_profile_json or {}).get("supervisor_drill"),
    }


@router.post("/suggest/{trainee_id}")
async def suggest(
    trainee_id: str,
    body: Suggestion,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    trainee = await assigned(db, user, trainee_id)
    if not body.message.strip():
        raise HTTPException(400, "Write a suggestion first")
    db.add(CoachNote(trainee_id=trainee.id, coach_id=user.id, message=body.message.strip()))
    await db.commit()
    return {"saved": True}


@router.delete("/notes/{note_id}")
async def delete_note(
    note_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note = await db.get(CoachNote, note_id)
    if not note or note.coach_id != user.id:
        raise HTTPException(404, "Suggestion not found")
    await assigned(db, user, note.trainee_id)
    await db.delete(note)
    await db.commit()
    return {"deleted": True}


@router.put("/drill/{trainee_id}")
async def set_drill(
    trainee_id: str,
    body: DrillUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    trainee = await assigned(db, user, trainee_id)
    profile = await lock_profile(db, trainee.id)
    if body.drill is None:
        profile.pop("supervisor_drill", None)
    else:
        profile["supervisor_drill"] = {
            "skill": body.drill.skill.strip(),
            "call_type": body.drill.call_type,
            "difficulty": body.drill.difficulty,
            "target_score": body.drill.target_score,
            "note": body.drill.note.strip(),
            "assigned_by": user.display_name,
            "assigned_at": datetime.now(timezone.utc).date().isoformat(),
            "completed": False,
        }
    await db.execute(update(User).where(User.id == trainee.id).values(skill_profile_json=profile))
    await db.commit()
    return {"saved": True, "assigned_drill": profile.get("supervisor_drill")}


@router.post("/drill/complete")
async def complete_drill(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    profile = await lock_profile(db, user.id)
    drill = profile.get("supervisor_drill")
    if not drill:
        raise HTTPException(404, "No drill assigned")
    profile["supervisor_drill"] = {
        **drill,
        "completed": True,
        "completed_at": datetime.now(timezone.utc).date().isoformat(),
    }
    await db.execute(update(User).where(User.id == user.id).values(skill_profile_json=profile))
    await db.commit()
    return {"saved": True, "assigned_drill": profile["supervisor_drill"]}


@router.post("/acknowledge/{note_id}")
async def acknowledge(note_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    note = await db.get(CoachNote, note_id)
    if not note or note.trainee_id != user.id:
        raise HTTPException(404, "Suggestion not found")
    await assigned(db, await db.get(User, note.coach_id), user.id)
    note.acknowledged = True
    await db.commit()
    return {"saved": True}
