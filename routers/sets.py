from fastapi import APIRouter, HTTPException, status, Depends
from schemas.sets_schemas import setCreate, setResponse, setUpdate
from typing import Annotated
from sqlalchemy import select
from sqlalchemy.orm import Session
from database import get_db
from models import exercises_in_workout_table, sets_table

router = APIRouter()

#gets:
@router.get("/workout-exercises/{workout_exercise_id}/sets", response_model=list[setResponse])
def get_sets_in_exercise(workout_exercise_id : int, db : Annotated[Session, Depends(get_db)]):

    result = db.execute(select(exercises_in_workout_table).where(exercises_in_workout_table.id == workout_exercise_id))
    exercise_exist = result.scalars().first()

    if not exercise_exist:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found")
    else:
        result = db.execute(select(sets_table).where(sets_table.exercise_in_workout_id == workout_exercise_id))
        return result.scalars().all()

#posts:
@router.post("/workout-exercises/{workout_exercise_id}/sets", response_model=setResponse, status_code=status.HTTP_201_CREATED)
def create_set_in_exercise(workout_exercise_id : int, set : setCreate ,db : Annotated[Session, Depends(get_db)]):

    result = db.execute(select(exercises_in_workout_table).where(exercises_in_workout_table.id == workout_exercise_id))
    exercise = result.scalars().first()

    if not exercise:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="exercise not found")
    else:
        new_set = sets_table(
            exercise_in_workout_id = workout_exercise_id,
            set_number = set.set_number,
            resting_time = set.resting_time,
            weight = set.weight,
            reps = set.reps,
            rep_goal = set.rep_goal
        )

    db.add(new_set)
    db.commit()
    db.refresh(new_set)

    return new_set


#patch
@router.patch("/sets/{set_id}", response_model=setResponse)
def update_set_in_exercise_partial(set_id : int, new_data : setUpdate, db : Annotated[Session, Depends(get_db)]):

    result = db.execute(select(sets_table).where(sets_table.id == set_id))
    set = result.scalars().first()
    if not set:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="set not found")

    REQUIRED_FIELDS = {"set_number", "reps", "rep_goal"}
    new_data = new_data.model_dump(exclude_unset=True)
    for field, value in new_data.items():
        if value is None and field in REQUIRED_FIELDS:
            continue  # ignore null for required columns instead of crashing
        setattr(set, field, value)
        
    db.commit()
    db.refresh(set)

    return set


#delete
@router.delete("/sets/{set_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_set_in_exercise(set_id : int, db : Annotated[Session, Depends(get_db)]):

    result = db.execute(select(sets_table).where(sets_table.id == set_id))
    set = result.scalars().first()
    if not set:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="set not found")

    db.delete(set)
    db.commit()