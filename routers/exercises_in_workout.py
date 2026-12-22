from fastapi import APIRouter, HTTPException, status, Depends
from schemas.exercises_in_workout_schemas import exercise_in_workout_Create, exercise_in_workout_response, exercise_in_workout_update, workoutOrder
from typing import Annotated
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_db
from models import Workouts_table, exercises_table, exercises_in_workout_table
from auth import current_user

router = APIRouter()

#gets:
@router.get("/workouts/{workout_id}/workout-exercises", response_model=list[exercise_in_workout_response])
async def get_exercises_in_workout(workout_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    # another user's workout is reported as not found
    result = await db.execute(select(Workouts_table).where(Workouts_table.id == workout_id, Workouts_table.user_id == current_user.id))
    workout_exist = result.scalars().first()

    if not workout_exist:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workout not found")
    else:
        result = await db.execute(select(exercises_in_workout_table).where(exercises_in_workout_table.workout_id == workout_id))
        exercises = result.scalars().all()
        return exercises


#posts:
@router.post("/workouts/{workout_id}/workout-exercises", response_model=exercise_in_workout_response, status_code=status.HTTP_201_CREATED)
async def create_exercise_in_workout(workout_id : int, exercise : exercise_in_workout_Create, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(Workouts_table).where(Workouts_table.id == workout_id, Workouts_table.user_id == current_user.id))
    workout = result.scalars().first()
    if not workout:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workout not found")

    result = await db.execute(select(exercises_table).where(exercises_table.id == exercise.exercise_id))
    exercise_exist = result.scalars().first()
    if not exercise_exist:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found, please add it first")

    if exercise_exist.user_id is not None and exercise_exist.user_id != workout.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found")

    result = await db.execute(select(exercises_in_workout_table).where(exercise.placement_in_workout == exercises_in_workout_table.placement_in_workout, workout_id == exercises_in_workout_table.workout_id))
    if result.scalars().first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="exercise in this placement already exists")
    
    new_exercise = exercises_in_workout_table(
        workout_id = workout_id,
        exercise_id = exercise.exercise_id,
        placement_in_workout = exercise.placement_in_workout
    )

    db.add(new_exercise)
    await db.commit()
    await db.refresh(new_exercise)

    return new_exercise


#patch
@router.patch("/workout-exercises/{workout_exercise_id}", response_model=exercise_in_workout_response)
async def update_exercise_in_workout_partial(workout_exercise_id : int, new_data : exercise_in_workout_update, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    # the join reaches the workout, to check who owns it
    result = await db.execute(select(exercises_in_workout_table).join(exercises_in_workout_table.workout).where(exercises_in_workout_table.id == workout_exercise_id, Workouts_table.user_id == current_user.id))
    exercise = result.scalars().first()
    if not exercise:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found")

    new_data = new_data.model_dump(exclude_none=True)

    if "placement_in_workout" in new_data:
        result = await db.execute(select(exercises_in_workout_table).where(
            exercises_in_workout_table.workout_id == exercise.workout_id,
            exercises_in_workout_table.placement_in_workout == new_data["placement_in_workout"],
            exercises_in_workout_table.id != workout_exercise_id,
        ))
        if result.scalars().first():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="exercise in this placement already exists")

    for field, value in new_data.items():
        setattr(exercise, field, value)
    await db.commit()
    await db.refresh(exercise)

    return exercise


#put
@router.put("/workouts/{workout_id}/order", response_model=list[exercise_in_workout_response])
async def reorder_exercises_in_workout(workout_id : int, order : workoutOrder, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    # another user's workout is reported as not found
    result = await db.execute(select(Workouts_table).where(Workouts_table.id == workout_id, Workouts_table.user_id == current_user.id))
    if not result.scalars().first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workout not found")

    result = await db.execute(select(exercises_in_workout_table).where(exercises_in_workout_table.workout_id == workout_id))
    slots = {slot.id: slot for slot in result.scalars().all()}

    # duplicates are already refused by the schema, so equal sets = every slot listed exactly once
    if set(order.slot_ids) != set(slots):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="the order must list every exercise in the workout exactly once")

    # first in the list gets position 1, the next 2, and so on
    for position, slot_id in enumerate(order.slot_ids, start=1):
        slots[slot_id].placement_in_workout = position
    await db.commit()

    return [slots[slot_id] for slot_id in order.slot_ids]


#delete
@router.delete("/workout-exercises/{workout_exercise_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_exercise_in_workout(workout_exercise_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(exercises_in_workout_table).join(exercises_in_workout_table.workout).where(exercises_in_workout_table.id == workout_exercise_id, Workouts_table.user_id == current_user.id))
    exercise = result.scalars().first()
    if not exercise:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found")

    await db.delete(exercise)
    await db.commit()