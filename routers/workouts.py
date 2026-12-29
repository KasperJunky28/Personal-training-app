from fastapi import APIRouter, HTTPException, status, Depends
from schemas.workouts_schemas import workoutCreate, workoutUpdate, workoutFullResponse, workoutListItem, workoutExerciseSave
from typing import Annotated
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_db
from models import Workouts_table, workout_days_table, exercises_table, exercises_in_workout_table, planned_sets_table, sessions_table
from auth import current_user

router = APIRouter()

async def has_sessions(workout_id : int, db : AsyncSession) -> bool:
    # one session is enough to know, so there's no need to load them all
    result = await db.execute(select(sessions_table.id).where(sessions_table.workout_id == workout_id).limit(1))
    return result.first() is not None


async def load_workout(workout_id : int, user_id : int, db : AsyncSession) -> Workouts_table:
    """The user's workout with its exercises and their sets, or a 404."""
    # load everything the response needs now: in async code it can't be loaded later, while the response is built
    result = await db.execute(
        select(Workouts_table)
        .where(Workouts_table.id == workout_id, Workouts_table.user_id == user_id)
        .options(
            selectinload(Workouts_table.exercises_in_workout).selectinload(exercises_in_workout_table.exercise),
            selectinload(Workouts_table.exercises_in_workout).selectinload(exercises_in_workout_table.planned_sets),
        )
        # after a save: read everything from the database again, instead of reusing what is in memory
        .execution_options(populate_existing=True)
    )
    workout = result.scalars().first()
    # another user's workout is reported as not found, so it doesn't reveal that it exists
    if not workout:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workout not found")

    workout.weight_unit_locked = await has_sessions(workout_id, db)  # not a column, only for the response
    return workout


async def set_exercises(workout : Workouts_table, exercises : list[workoutExerciseSave], user_id : int, db : AsyncSession):
    """Make the workout's exercises and planned sets match the list. Doesn't commit."""
    slots = {slot.id: slot for slot in workout.exercises_in_workout}

    # --- first check everything, and only then change anything
    wanted_ids = {exercise.exercise_id for exercise in exercises}
    result = await db.execute(select(exercises_table.id).where(
        exercises_table.id.in_(wanted_ids),
        or_(exercises_table.user_id.is_(None), exercises_table.user_id == user_id),  # public, or the user's own
    ))
    if wanted_ids != set(result.scalars().all()):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found")

    for exercise in exercises:
        if exercise.id is None:
            continue
        if exercise.id not in slots:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="an exercise in the list isn't part of this workout")
        # the slot's history belongs to its exercise: bench press must not get the "last time" of a squat
        if exercise.exercise_id != slots[exercise.id].exercise_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="an exercise can't be swapped for another one, remove it and add a new one")

    # --- then build the new list: reuse the slot if it's already in the workout, or make a new one
    new_slots = []
    for position, exercise in enumerate(exercises, start=1):
        slot = slots[exercise.id] if exercise.id else exercises_in_workout_table(exercise_id=exercise.exercise_id)
        slot.placement_in_workout = position
        slot.planned_sets = [
            planned_sets_table(set_number=number, rep_goal=planned.rep_goal, weight=planned.weight, resting_time=planned.resting_time)
            for number, planned in enumerate(exercise.planned_sets, start=1)
        ]
        new_slots.append(slot)

    # slots that aren't in the new list are deleted (their logged sets stay in the history)
    workout.exercises_in_workout = new_slots


#gets:
@router.get("/users/{user_id}/workouts", response_model=list[workoutListItem])
async def get_user_workouts(user_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not Authorized")

    # each result is a pair: the workout, and how many exercises it has.
    # An outer join also keeps the workouts that have no exercises (their count is 0).
    result = await db.execute(
        select(Workouts_table, func.count(exercises_in_workout_table.id))
        .outerjoin(Workouts_table.exercises_in_workout)
        .where(Workouts_table.user_id == user_id)
        .group_by(Workouts_table.id)
        .order_by(Workouts_table.id)
    )
    workouts = []
    for workout, exercise_count in result.all():
        workout.exercise_count = exercise_count  # not a column, only for the response
        workouts.append(workout)
    return workouts


@router.get("/workouts/{workout_id}", response_model=workoutFullResponse)
async def get_workout(workout_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    return await load_workout(workout_id, current_user.id, db)


#posts:
@router.post("/users/{user_id}/workouts", response_model=workoutFullResponse, status_code=status.HTTP_201_CREATED)
async def create_workout(user_id : int, workout : workoutCreate, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not Authorized")

    new_workout = Workouts_table(
        user_id = user_id,
        title = workout.title,
        weight_unit = workout.weight_unit,
        days = [workout_days_table(weekday=day) for day in workout.days]
    )
    await set_exercises(new_workout, workout.exercises, user_id, db)

    # one commit for everything: the workout is saved with all its exercises and sets, or not at all
    db.add(new_workout)
    await db.commit()

    return await load_workout(new_workout.id, user_id, db)


#patch
@router.patch("/workouts/{workout_id}", response_model=workoutFullResponse)
async def update_workout_partial(workout_id : int, new_data : workoutUpdate, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    workout = await load_workout(workout_id, current_user.id, db)

    exercises = new_data.exercises
    new_data = new_data.model_dump(exclude_none=True, exclude={"exercises"})

    # the weights logged so far are in the old unit: 80 kg would turn into 80 lbs
    new_unit = new_data.get("weight_unit", workout.weight_unit)
    if new_unit != workout.weight_unit and workout.weight_unit_locked:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="the weight unit can't be changed after the first session")

    # None = the exercises weren't sent, so they stay. An empty list removes them all.
    if exercises is not None:
        await set_exercises(workout, exercises, current_user.id, db)

    # days are rows in their own table, so they can't be set like a normal field
    if "days" in new_data:
        workout.days = [workout_days_table(weekday=day) for day in new_data.pop("days")]
    for field, value in new_data.items():
        setattr(workout, field, value)
    await db.commit()

    return await load_workout(workout_id, current_user.id, db)


#delete
@router.delete("/workouts/{workout_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workout(workout_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(Workouts_table).where(Workouts_table.id == workout_id, Workouts_table.user_id == current_user.id))
    workout = result.scalars().first()
    if not workout:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workout not found")

    # an open session without its workout would have no exercises, and would block starting another one
    result = await db.execute(select(sessions_table).where(sessions_table.workout_id == workout_id, sessions_table.finished_at.is_(None)))
    if result.scalars().first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="finish or discard the session first")

    # its past sessions stay: their workout_id becomes empty (see Workouts_table.sessions)
    await db.delete(workout)
    await db.commit()