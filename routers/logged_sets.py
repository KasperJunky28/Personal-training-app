from fastapi import APIRouter, HTTPException, Response, status, Depends
from schemas.logged_sets_schemas import loggedSetCreate, loggedSetResponse, loggedSetUpdate
from typing import Annotated
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_db
from models import exercises_in_workout_table, logged_sets_table, sessions_table
from auth import current_user
from routers.sessions import get_own_session

router = APIRouter()

async def get_own_logged_set(logged_set_id : int, current_user, db : AsyncSession):
    # logged set -> session, to check who owns it; another user's set is reported as not found
    result = await db.execute(select(logged_sets_table).join(logged_sets_table.session).where(logged_sets_table.id == logged_set_id, sessions_table.user_id == current_user.id))
    logged_set = result.scalars().first()
    if not logged_set:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="logged set not found")
    return logged_set


#posts:
@router.post("/sessions/{session_id}/sets", response_model=loggedSetResponse, status_code=status.HTTP_201_CREATED)
async def create_logged_set(session_id : int, data : loggedSetCreate, response : Response, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    session = await get_own_session(session_id, current_user, db)
    if session.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="session already finished")

    # the slot must be part of this session's workout
    result = await db.execute(select(exercises_in_workout_table).where(
        exercises_in_workout_table.id == data.exercise_in_workout_id,
        exercises_in_workout_table.workout_id == session.workout_id,
    ))
    slot = result.scalars().first()
    if not slot:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="this exercise is not in the session's workout")

    # the same set ticked again (a double tap, or new numbers): replace it instead of adding a copy
    result = await db.execute(select(logged_sets_table).where(
        logged_sets_table.session_id == session.id,
        logged_sets_table.exercise_in_workout_id == slot.id,
        logged_sets_table.set_number == data.set_number,
    ))
    logged_set = result.scalars().first()
    if logged_set:
        logged_set.reps = data.reps
        logged_set.weight = data.weight
        response.status_code = status.HTTP_200_OK
    else:
        logged_set = logged_sets_table(
            session_id = session.id,
            exercise_in_workout_id = slot.id,
            exercise_id = slot.exercise_id,     # taken from the slot, so it can't be wrong
            set_number = data.set_number,
            reps = data.reps,
            weight = data.weight,
        )
        db.add(logged_set)

    await db.commit()
    await db.refresh(logged_set)

    return logged_set


#patch
@router.patch("/logged-sets/{logged_set_id}", response_model=loggedSetResponse)
async def update_logged_set_partial(logged_set_id : int, new_data : loggedSetUpdate, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    # allowed on finished sessions too, to fix a typo afterwards
    logged_set = await get_own_logged_set(logged_set_id, current_user, db)

    REQUIRED_FIELDS = {"reps"}
    new_data = new_data.model_dump(exclude_unset=True)
    for field, value in new_data.items():
        if value is None and field in REQUIRED_FIELDS:
            continue  # ignore null for required columns; a null weight means bodyweight
        setattr(logged_set, field, value)

    await db.commit()
    await db.refresh(logged_set)

    return logged_set


#delete
@router.delete("/logged-sets/{logged_set_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_logged_set(logged_set_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    logged_set = await get_own_logged_set(logged_set_id, current_user, db)

    await db.delete(logged_set)
    await db.commit()
