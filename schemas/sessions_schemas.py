from datetime import UTC, datetime
from typing import Annotated
from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict
from schemas.exercises_schemas import ExerciseResponse
from schemas.logged_sets_schemas import loggedSetResponse
from schemas.planned_sets_schemas import plannedSetResponse
from schemas.workouts_schemas import WeightUnit

def mark_as_utc(value : datetime | None) -> datetime | None:
    # The database gives times back without a timezone, but they are saved in UTC.
    # Marking them as UTC makes the API send "...+00:00", so the browser converts them to local time correctly.
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value

UtcDatetime = Annotated[datetime, AfterValidator(mark_as_utc)]

class sessionResponse(BaseModel):
    id : int
    user_id : int
    workout_id : int | None = None
    workout_title : str
    weight_unit : WeightUnit
    started_at : UtcDatetime
    finished_at : UtcDatetime | None = None

    model_config = ConfigDict(from_attributes=True)

class sessionFinish(BaseModel):
    # optional: when the session really ended (for a session you forgot to finish).
    # Must include a timezone ("...Z" or "+02:00"). Left out = now.
    finished_at : AwareDatetime | None = None

# ---- the whole session in one response (start and GET /sessions/{id})

class lastTimeSet(BaseModel):
    """One set from the last time this exercise slot was done in this workout."""
    set_number : int
    reps : int
    weight : float | None = None

    model_config = ConfigDict(from_attributes=True)

class sessionExercise(BaseModel):
    """One exercise slot of the workout, with everything the Start workout page needs."""
    id : int                                   # the exercise-in-workout id
    placement_in_workout : int
    exercise : ExerciseResponse
    planned_sets : list[plannedSetResponse]
    last_time : list[lastTimeSet]              # empty = never done in this workout before
    goal_reached : bool                        # every planned set hit its rep goal last time
    progress_message : str | None = None       # shown when goal_reached (placeholder until the AI coach)
    logged_sets : list[loggedSetResponse]      # what was logged so far in this session

    model_config = ConfigDict(from_attributes=True)

class sessionFullResponse(sessionResponse):
    # empty if the workout was deleted
    exercises : list[sessionExercise]

