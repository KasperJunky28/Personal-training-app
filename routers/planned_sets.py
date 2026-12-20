from fastapi import APIRouter, HTTPException, status, Depends
from schemas.planned_sets_schemas import plannedSetCreate, plannedSetResponse, plannedSetUpdate
from typing import Annotated
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_db
from models import Workouts_table, exercises_in_workout_table, planned_sets_table
from auth import current_user

router = APIRouter()

#gets:
@router.get("/workout-exercises/{workout_exercise_id}/planned-sets", response_model=list[plannedSetResponse])
async def get_planned_sets(workout_exercise_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    # the join reaches the workout, to check who owns it
    result = await db.execute(select(exercises_in_workout_table).join(exercises_in_workout_table.workout).where(exercises_in_workout_table.id == workout_exercise_id, Workouts_table.user_id == current_user.id))
    exercise_exist = result.scalars().first()

    if not exercise_exist:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found")
    else:
        result = await db.execute(select(planned_sets_table).where(planned_sets_table.exercise_in_workout_id == workout_exercise_id))
        return result.scalars().all()

#posts:
@router.post("/workout-exercises/{workout_exercise_id}/planned-sets", response_model=plannedSetResponse, status_code=status.HTTP_201_CREATED)
async def create_planned_set(workout_exercise_id : int, set : plannedSetCreate, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(exercises_in_workout_table).join(exercises_in_workout_table.workout).where(exercises_in_workout_table.id == workout_exercise_id, Workouts_table.user_id == current_user.id))
    exercise = result.scalars().first()

    if not exercise:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found")
    else:
        new_set = planned_sets_table(
            exercise_in_workout_id = workout_exercise_id,
            set_number = set.set_number,
            rep_goal = set.rep_goal,
            weight = set.weight,
            resting_time = set.resting_time
        )

    db.add(new_set)
    await db.commit()
    await db.refresh(new_set)

    return new_set


#patch
@router.patch("/planned-sets/{set_id}", response_model=plannedSetResponse)
async def update_planned_set_partial(set_id : int, new_data : plannedSetUpdate, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    # set -> exercise in workout -> workout, to check who owns it
    result = await db.execute(select(planned_sets_table).join(planned_sets_table.exercise_in_workout).join(exercises_in_workout_table.workout).where(planned_sets_table.id == set_id, Workouts_table.user_id == current_user.id))
    set = result.scalars().first()
    if not set:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="planned set not found")

    REQUIRED_FIELDS = {"set_number", "rep_goal"}
    new_data = new_data.model_dump(exclude_unset=True)
    for field, value in new_data.items():
        if value is None and field in REQUIRED_FIELDS:
            continue  # ignore null for required columns instead of crashing
        setattr(set, field, value)
        
    await db.commit()
    await db.refresh(set)

    return set


#delete
@router.delete("/planned-sets/{set_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_planned_set(set_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(planned_sets_table).join(planned_sets_table.exercise_in_workout).join(exercises_in_workout_table.workout).where(planned_sets_table.id == set_id, Workouts_table.user_id == current_user.id))
    set = result.scalars().first()
    if not set:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="planned set not found")

    await db.delete(set)
    await db.commit()