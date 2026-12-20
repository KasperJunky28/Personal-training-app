from pydantic import BaseModel, ConfigDict, Field

# A logged set is what was actually done in a session ("8 reps at 80kg")

class loggedSetCreate(BaseModel):
    # the exercise slot in the workout; the server finds the exercise from it
    exercise_in_workout_id : int = Field(ge=1)
    set_number : int = Field(ge=1)
    reps : int = Field(ge=1)
    weight : float | None = Field(default=None, ge=0)

class loggedSetResponse(BaseModel):
    id : int
    session_id : int
    exercise_in_workout_id : int | None = None
    exercise_id : int
    set_number : int
    reps : int
    weight : float | None = None

    model_config = ConfigDict(from_attributes=True)

class loggedSetUpdate(BaseModel):
    # fixing a typo after ticking a set: only the numbers can change, not which exercise it was for
    reps : int | None = Field(default=None, ge=1)
    weight : float | None = Field(default=None, ge=0)
