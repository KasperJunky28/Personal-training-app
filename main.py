from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from database import Base, engine
from routers import users, workouts, sets, exercises, exercises_in_workout

@asynccontextmanager
async def lifespan(_app:FastAPI):
    #startapp
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    #shutdown
    await engine.dispose()

app = FastAPI(lifespan=lifespan)

app.mount("/frontend", StaticFiles(directory="frontend"), name="frontend")

@app.get("/login", include_in_schema=False)
async def login_page():
    return FileResponse("frontend/login.html")

app.include_router(users.router, prefix="/users", tags=["users"])
app.include_router(exercises.router, prefix="/exercises", tags=["exercises"])
app.include_router(workouts.router, tags=["workouts"])
app.include_router(exercises_in_workout.router, tags=["exercises in workout"])
app.include_router(sets.router, tags=["sets"])