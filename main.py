from fastapi import FastAPI, HTTPException, Request, status, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as starletteHTTPException
from fastapi.staticfiles import StaticFiles
from typing import Annotated
from sqlalchemy import select
from sqlalchemy.orm import Session
from database import Base, engine, get_db
from models import Users_table, Workouts_table, sets_table, exercises_table, exercises_in_workout_table
from routers import users, workouts, sets, exercises, exercises_in_workout

Base.metadata.create_all(bind=engine)
app = FastAPI()

app.mount("/frontend", StaticFiles(directory="frontend"), name="frontend")

app.include_router(users.router, prefix="/users", tags=["users"])
app.include_router(exercises.router, prefix="/exercises", tags=["exercises"])
app.include_router(workouts.router, tags=["workouts"])
app.include_router(exercises_in_workout.router, tags=["exercises in workout"])
app.include_router(sets.router, tags=["sets"])