from datetime import UTC, datetime, timedelta
from fastapi import APIRouter, HTTPException, Query, Response, status, Depends
from schemas.sessions_schemas import sessionFinish, sessionFullResponse, sessionResponse
from typing import Annotated
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_db
from models import Workouts_table, exercises_in_workout_table, sessions_table
from progress import goal_reached, last_time_by_slot, progress_message
from auth import current_user

router = APIRouter()

def utc_now() -> datetime:
    # saved without a timezone (SQLite can't store one), always in UTC
    return datetime.now(UTC).replace(tzinfo=None)

# a finish time a little in the future is allowed, in case the phone's clock is slightly ahead
CLOCK_TOLERANCE = timedelta(minutes=1)

async def get_own_session(session_id : int, current_user, db : AsyncSession):
    # another user's session is reported as not found, so it doesn't reveal that it exists
    result = await db.execute(select(sessions_table).where(sessions_table.id == session_id, sessions_table.user_id == current_user.id))
    session = result.scalars().first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="session not found")
    return session

async def full_session(session_id : int, db : AsyncSession) -> sessionFullResponse:
    """The session with its workout's exercises, "last time", goal reached and the sets logged so far."""
    slot = Workouts_table.exercises_in_workout
    result = await db.execute(
        select(sessions_table)
        .where(sessions_table.id == session_id)
        .options(
            selectinload(sessions_table.logged_sets),
            selectinload(sessions_table.workout).selectinload(slot).selectinload(exercises_in_workout_table.exercise),
            selectinload(sessions_table.workout).selectinload(slot).selectinload(exercises_in_workout_table.planned_sets),
        )
        # reload the links even if this session object is already in memory
        .execution_options(populate_existing=True)
    )
    session = result.scalars().one()

    exercises = []
    if session.workout:
        slots = session.workout.exercises_in_workout
        last_time = await last_time_by_slot(db, session.workout.id, [s.id for s in slots], session.started_at)
        for s in slots:
            last = last_time.get(s.id, [])
            reached = goal_reached(s.planned_sets, last)
            exercises.append({
                "id": s.id,
                "placement_in_workout": s.placement_in_workout,
                "exercise": s.exercise,
                "planned_sets": s.planned_sets,
                "last_time": last,
                "goal_reached": reached,
                "progress_message": progress_message(reached),
                "logged_sets": [logged for logged in session.logged_sets if logged.exercise_in_workout_id == s.id],
            })

    return sessionFullResponse.model_validate(
        {**sessionResponse.model_validate(session).model_dump(), "exercises": exercises},
        from_attributes=True,
    )

#gets:
@router.get("/users/{user_id}/sessions", response_model=list[sessionResponse])
async def get_user_sessions(user_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)],
                            limit : Annotated[int | None, Query(ge=1, le=100)] = None):

    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not Authorized")

    # newest first, a session still in progress included; no limit = all of them
    result = await db.execute(
        select(sessions_table)
        .where(sessions_table.user_id == user_id)
        .order_by(sessions_table.started_at.desc(), sessions_table.id.desc())
        .limit(limit)
    )
    return result.scalars().all()


@router.get("/sessions/{session_id}", response_model=sessionFullResponse)
async def get_session(session_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    session = await get_own_session(session_id, current_user, db)
    return await full_session(session.id, db)

#posts:
@router.post("/workouts/{workout_id}/sessions", response_model=sessionFullResponse, status_code=status.HTTP_201_CREATED)
async def start_session(workout_id : int, response : Response, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(Workouts_table).where(Workouts_table.id == workout_id, Workouts_table.user_id == current_user.id))
    workout = result.scalars().first()
    if not workout:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workout not found")

    # only one session can be in progress at a time
    result = await db.execute(select(sessions_table).where(sessions_table.user_id == current_user.id, sessions_table.finished_at.is_(None)))
    open_session = result.scalars().first()
    if open_session:
        if open_session.workout_id == workout_id:
            # Start on the same workout again (a reload, or a second tab) resumes it
            response.status_code = status.HTTP_200_OK
            return await full_session(open_session.id, db)
        # a different workout: refuse, and say which session is open so the page can offer to resume, finish or discard it
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
            "message": "another session is in progress",
            "session": sessionResponse.model_validate(open_session).model_dump(mode="json"),
        })

    new_session = sessions_table(
        user_id = current_user.id,
        workout_id = workout.id,
        workout_title = workout.title,
        weight_unit = workout.weight_unit,
        started_at = utc_now()
    )

    db.add(new_session)
    await db.commit()

    return await full_session(new_session.id, db)


#patch
@router.patch("/sessions/{session_id}", response_model=sessionResponse)
async def finish_session(session_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)], data : sessionFinish | None = None):

    session = await get_own_session(session_id, current_user, db)
    if session.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="session already finished")

    now = utc_now()
    if data is None or data.finished_at is None:
        finished_at = now
    else:
        # convert the given time to UTC without a timezone, the way times are saved
        finished_at = data.finished_at.astimezone(UTC).replace(tzinfo=None)
        if finished_at < session.started_at:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="finish time is before the start")
        if finished_at > now + CLOCK_TOLERANCE:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="finish time is in the future")

    session.finished_at = finished_at
    await db.commit()
    await db.refresh(session)

    return session


#delete
@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(session_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    # works for a session in progress too (discard it); its logged sets are deleted with it
    session = await get_own_session(session_id, current_user, db)
    await db.delete(session)
    await db.commit()
