from datetime import UTC, datetime, timedelta
from fastapi import APIRouter, HTTPException, Response, status, Depends
from schemas.sessions_schemas import sessionFinish, sessionResponse
from typing import Annotated
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_db
from models import Workouts_table, sessions_table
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

#gets:
@router.get("/sessions/{session_id}", response_model=sessionResponse)
async def get_session(session_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    return await get_own_session(session_id, current_user, db)

#posts:
@router.post("/workouts/{workout_id}/sessions", response_model=sessionResponse, status_code=status.HTTP_201_CREATED)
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
            return open_session
        # a different workout: refuse, and say which session is open so the page can offer to resume, finish or discard it
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
            "message": "another session is in progress",
            "session": sessionResponse.model_validate(open_session).model_dump(mode="json"),
        })

    new_session = sessions_table(
        user_id = current_user.id,
        workout_id = workout.id,
        workout_title = workout.title,
        started_at = utc_now()
    )

    db.add(new_session)
    await db.commit()
    await db.refresh(new_session)

    return new_session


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
