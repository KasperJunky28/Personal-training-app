from fastapi import APIRouter, HTTPException, status, Depends
from schemas.exercises_schemas import ExerciseCreate, ExerciseResponse, ExerciseUpdate
from typing import Annotated
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_db
from models import Users_table, exercises_table, exercises_in_workout_table, logged_sets_table
from auth import current_user

router = APIRouter()

#gets:
@router.get("/{exercise_id}", response_model=ExerciseResponse)
async def get_exercise(exercise_id: int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    # public exercises and the user's own; another user's private exercise is reported as not found
    result = await db.execute(select(exercises_table).where(exercises_table.id == exercise_id, or_(exercises_table.user_id.is_(None), exercises_table.user_id == current_user.id)))
    exercise = result.scalars().first()
    if exercise:
        return exercise
    else:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found")
    
@router.get("", response_model=list[ExerciseResponse])
async def get_exercises(current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)], user_id : int | None = None):

    if user_id is None:
        result = await db.execute(select(exercises_table).where(exercises_table.user_id.is_(None)))
        exercises = result.scalars().all()
        return exercises
    
    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not Authorized")

    result = await db.execute(select(exercises_table).where(or_(exercises_table.user_id.is_(None), exercises_table.user_id == user_id)))
    user_exercises = result.scalars().all()
    return user_exercises


#posts:
@router.post("", response_model=ExerciseResponse, status_code=status.HTTP_201_CREATED)
async def create_exercise(exercise : ExerciseCreate, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)], user_id : int | None = None):

    # without user_id the exercise would be public, and public exercises can't be changed through the API
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="public exercises can't be changed")

    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not Authorized")


    result = await db.execute(select(exercises_table).where(exercises_table.title == exercise.title, or_(exercises_table.user_id.is_(None),exercises_table.user_id == user_id)))
    exercise_exist = result.scalars().first()
    if exercise_exist:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="exercise already exists")

    new_exercise = exercises_table(
        title = exercise.title,
        body_part = exercise.body_part,
        user_id = user_id
    )

    db.add(new_exercise)
    await db.commit()
    await db.refresh(new_exercise)

    return new_exercise


#patch
@router.patch("/{exercise_id}", response_model=ExerciseResponse)
async def update_exercise_partial(exercise_id : int, new_data : ExerciseUpdate, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(exercises_table).where(exercises_table.id == exercise_id, or_(exercises_table.user_id.is_(None), exercises_table.user_id == current_user.id)))
    exercise = result.scalars().first()
    if not exercise:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found")

    if exercise.user_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="public exercises can't be changed")

    new_data = new_data.model_dump(exclude_none=True)

    if "title" in new_data:
        result = await db.execute(select(exercises_table).where
            (exercises_table.title == new_data["title"],or_(exercises_table.user_id.is_(None), exercises_table.user_id == exercise.user_id),exercises_table.id != exercise_id,))        
        duplicate = result.scalars().first()
        if duplicate:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="exercise already exists")

    for field, value in new_data.items():
        setattr(exercise, field, value)

    await db.commit()
    await db.refresh(exercise)

    return exercise


#delete
@router.delete("/{exercise_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_exercise(exercise_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(exercises_table).where(exercises_table.id == exercise_id, or_(exercises_table.user_id.is_(None), exercises_table.user_id == current_user.id)))
    exercise = result.scalars().first()
    if not exercise:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found")

    if exercise.user_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="public exercises can't be changed")

    result = await db.execute(select(exercises_in_workout_table).where(exercises_in_workout_table.exercise_id == exercise_id))
    if result.scalars().first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="exercise is used in a workout")

    # past sessions need the exercise to know what was lifted
    result = await db.execute(select(logged_sets_table).where(logged_sets_table.exercise_id == exercise_id).limit(1))
    if result.scalars().first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="exercise has logged history")
    
    await db.delete(exercise)
    await db.commit()