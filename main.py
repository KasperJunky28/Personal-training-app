from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.exception_handlers import http_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from database import AsyncSessionLocal, Base, engine
from routers import users, workouts, planned_sets, exercises, exercises_in_workout, sessions, logged_sets
from starter_exercises import add_starter_exercises

@asynccontextmanager
async def lifespan(_app:FastAPI):
    #startapp
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as db:
        await add_starter_exercises(db)
    yield
    #shutdown
    await engine.dispose()

app = FastAPI(lifespan=lifespan)

# "no-cache" makes the browser ask the server before reusing a saved copy of a page,
# so changes to the frontend files show up on a normal reload
NO_CACHE = {"Cache-Control": "no-cache"}

class NoCacheStaticFiles(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.update(NO_CACHE)
        return response

app.mount("/frontend", NoCacheStaticFiles(directory="frontend"), name="frontend")

@app.exception_handler(StarletteHTTPException)
async def show_error(request, exc):
    if exc.status_code in (404,401) and "text/html" in request.headers.get("accept",""):
        return FileResponse("frontend/not-found.html", status_code=404, headers=NO_CACHE)
    return await http_exception_handler(request, exc)

# a temporary redirect (307): browsers don't remember it, so it can point to the dashboard later
@app.get("/", include_in_schema=False)
async def home_page():
    return RedirectResponse("/workouts")

@app.get("/login", include_in_schema=False)
async def login_page():
    return FileResponse("frontend/login.html", headers=NO_CACHE)

@app.get("/signup", include_in_schema=False)
async def signup_page():
    return FileResponse("frontend/signup.html", headers=NO_CACHE)

@app.get("/workouts", include_in_schema=False)
async def workouts_page():
    return FileResponse("frontend/workouts.html", headers=NO_CACHE)

app.include_router(users.router, prefix="/users", tags=["users"])
app.include_router(exercises.router, prefix="/exercises", tags=["exercises"])
app.include_router(workouts.router, tags=["workouts"])
app.include_router(exercises_in_workout.router, tags=["exercises in workout"])
app.include_router(planned_sets.router, tags=["planned sets"])
app.include_router(sessions.router, tags=["sessions"])
app.include_router(logged_sets.router, tags=["logged sets"])