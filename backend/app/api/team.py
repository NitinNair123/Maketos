"""Sales coaching is granted per trainee, independently from administrator rights."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import coaching_eligible, get_current_user, is_admin_user, require_admin
from app.database import get_db
from app.models.entities import CoachAssignment, CoachNote, CoachingDebrief, Customer, SimulationSession, User

router = APIRouter(prefix="/api/team", tags=["coaching"])


class Assignment(BaseModel):
    coach_id: str | None


class Suggestion(BaseModel):
    message: str = Field(min_length=1, max_length=800)


def eligible(coach, trainee):
    return bool(coach and trainee and coach.id != trainee.id and coach.is_active and trainee.is_active
                and coaching_eligible(coach) and coaching_eligible(trainee) and not is_admin_user(trainee)
                and coach.org_id == trainee.org_id)


def person(user):
    return {"id": user.id, "name": user.display_name, "username": user.username}


@router.get("/assignments")
async def assignments(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    users = (await db.scalars(select(User).where(User.is_active.is_(True)))).all()
    links = (await db.scalars(select(CoachAssignment))).all()
    return {"people": [{**person(u), "admin": is_admin_user(u)} for u in users if coaching_eligible(u)],
            "links": {link.trainee_id: link.coach_id for link in links}}


@router.put("/assignments/{trainee_id}")
async def assign(trainee_id: str, body: Assignment, admin: User = Depends(require_admin),
                 db: AsyncSession = Depends(get_db)):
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
    rows = await db.scalars(select(CoachNote).where(
        CoachNote.trainee_id == trainee_id, CoachNote.coach_id == coach_id
    ).order_by(CoachNote.created_at.desc()).limit(20))
    return [{"id": n.id, "message": n.message, "date": n.created_at.date().isoformat(),
             "acknowledged": n.acknowledged} for n in rows]


@router.get("")
async def overview(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    people = await db.scalars(select(User).join(CoachAssignment, User.id == CoachAssignment.trainee_id)
                              .where(CoachAssignment.coach_id == user.id).order_by(User.display_name))
    result = {"trainees": [person(t) for t in people if eligible(user, t)], "coach": None, "notes": []}
    link = await db.get(CoachAssignment, user.id)
    coach = await db.get(User, link.coach_id) if link else None
    if eligible(coach, user):
        result.update(coach=person(coach), notes=await notes(db, user.id, coach.id))
    return result


@router.get("/progress/{trainee_id}")
async def progress(trainee_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    trainee = await assigned(db, user, trainee_id)
    rows = await db.execute(select(SimulationSession.created_at, SimulationSession.final_outcome,
                                   Customer.world_state_json, CoachingDebrief.report_json)
                            .join(Customer, Customer.id == SimulationSession.customer_id)
                            .join(CoachingDebrief, CoachingDebrief.session_id == SimulationSession.id)
                            .where(SimulationSession.user_id == trainee.id,
                                   SimulationSession.status == "completed",
                                   SimulationSession.is_practice_branch.is_(False))
                            .order_by(SimulationSession.created_at.desc()).limit(20))
    calls = []
    for date, outcome, world, report in rows:
        card = report.get("methodology_scorecard") or {}
        voice = report.get("delivery") or {}
        calls.append({"date": date.date().isoformat(), "outcome": outcome,
                      "kind": world.get("psych", {}).get("call_type"), "method": card.get("overall_score"),
                      "skills": {s["label"]: s["score"] for s in card.get("stages", []) if "label" in s and "score" in s},
                      "fluency": voice.get("fluency"), "baseline": voice.get("baseline"),
                      "sections": voice.get("sections", []),
                      "confidence": voice.get("confidence"), "modulation": voice.get("modulation")})
    return {"trainee": person(trainee), "calls": calls, "notes": await notes(db, trainee.id, user.id)}


@router.post("/suggest/{trainee_id}")
async def suggest(trainee_id: str, body: Suggestion, user: User = Depends(get_current_user),
                  db: AsyncSession = Depends(get_db)):
    trainee = await assigned(db, user, trainee_id)
    if not body.message.strip():
        raise HTTPException(400, "Write a suggestion first")
    db.add(CoachNote(trainee_id=trainee.id, coach_id=user.id, message=body.message.strip()))
    await db.commit()
    return {"saved": True}


@router.post("/acknowledge/{note_id}")
async def acknowledge(note_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    note = await db.get(CoachNote, note_id)
    if not note or note.trainee_id != user.id:
        raise HTTPException(404, "Suggestion not found")
    await assigned(db, await db.get(User, note.coach_id), user.id)
    note.acknowledged = True
    await db.commit()
    return {"saved": True}
