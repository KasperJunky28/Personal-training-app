from fastapi import APIRouter, HTTPException, status, Depends
from schemas.workouts_schemas import workoutCreate, workoutResponse, workoutUpdate
from typing import Annotated
from sqlalchemy import select
from sqlalchemy.orm import Session
from database import get_db
from models import Users_table, Workouts_table

router = APIRouter()

#gets:
@router.get("/users/{user_id}/workouts", response_model=list[workoutResponse])
def get_user_workouts(user_id : int, db : Annotated[Session, Depends(get_db)]):

    result = db.execute(select(Users_table).where(Users_table.id == user_id))
    user = result.scalars().first()

    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="user not found")
    else:
        result = db.execute(select(Workouts_table).where(Workouts_table.user_id == user_id))
        workouts = result.scalars().all()
        return workouts


#posts:
@router.post("/users/{user_id}/workouts", response_model=workoutResponse, status_code=status.HTTP_201_CREATED)
def create_workout(user_id : int, workout : workoutCreate ,db : Annotated[Session, Depends(get_db)]):

    result = db.execute(select(Users_table).where(Users_table.id == user_id))
    user = result.scalars().first()

    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="user not found")

    new_workout = Workouts_table(
        user_id = user_id,
        title = workout.title,
        date = workout.date
    )

    db.add(new_workout)
    db.commit()
    db.refresh(new_workout)

    return new_workout


#patch
@router.patch("/workouts/{workout_id}", response_model=workoutResponse)
def update_workout_partial(workout_id : int, new_data : workoutUpdate, db : Annotated[Session, Depends(get_db)]):

    result = db.execute(select(Workouts_table).where(Workouts_table.id == workout_id))
    workout = result.scalars().first()
    if not workout:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workout not found")

    new_data = new_data.model_dump(exclude_none=True)
    for field, value in new_data.items():
        setattr(workout, field, value)
    db.commit()
    db.refresh(workout)

    return workout


#delete
@router.delete("/workouts/{workout_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workout(workout_id : int, db : Annotated[Session, Depends(get_db)]):

    result = db.execute(select(Workouts_table).where(Workouts_table.id == workout_id))
    workout = result.scalars().first()
    if not workout:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workout not found")

    db.delete(workout)
    db.commit()