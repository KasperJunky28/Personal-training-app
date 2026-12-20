from fastapi import APIRouter, HTTPException, status, Depends
from schemas.workouts_schemas import workoutCreate, workoutResponse, workoutUpdate
from typing import Annotated
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_db
from models import Users_table, Workouts_table, workout_days_table
from auth import current_user

router = APIRouter()

#gets:
@router.get("/users/{user_id}/workouts", response_model=list[workoutResponse])
async def get_user_workouts(user_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not Authorized")

    result = await db.execute(select(Workouts_table).where(Workouts_table.user_id == user_id))
    workouts = result.scalars().all()
    return workouts


#posts:
@router.post("/users/{user_id}/workouts", response_model=workoutResponse, status_code=status.HTTP_201_CREATED)
async def create_workout(user_id : int, workout : workoutCreate, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not Authorized")

    new_workout = Workouts_table(
        user_id = user_id,
        title = workout.title,
        days = [workout_days_table(weekday=day) for day in workout.days]
    )

    db.add(new_workout)
    await db.commit()
    await db.refresh(new_workout)

    return new_workout


#patch
@router.patch("/workouts/{workout_id}", response_model=workoutResponse)
async def update_workout_partial(workout_id : int, new_data : workoutUpdate, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    # another user's workout is reported as not found, so it doesn't reveal that it exists
    result = await db.execute(select(Workouts_table).where(Workouts_table.id == workout_id, Workouts_table.user_id == current_user.id))
    workout = result.scalars().first()
    if not workout:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workout not found")

    new_data = new_data.model_dump(exclude_none=True)
    # days are rows in their own table, so they can't be set like a normal field
    if "days" in new_data:
        workout.days = [workout_days_table(weekday=day) for day in new_data.pop("days")]
    for field, value in new_data.items():
        setattr(workout, field, value)
    await db.commit()
    await db.refresh(workout)

    return workout


#delete
@router.delete("/workouts/{workout_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workout(workout_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(Workouts_table).where(Workouts_table.id == workout_id, Workouts_table.user_id == current_user.id))
    workout = result.scalars().first()
    if not workout:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workout not found")

    await db.delete(workout)
    await db.commit()