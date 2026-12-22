from pydantic import BaseModel, ConfigDict, Field

# A planned set is a target ("8 reps at 80kg, rest 90s"), so it has a rep goal but no reps done

class plannedSetCreate(BaseModel):
    set_number : int = Field(ge=1)
    rep_goal : int = Field(ge=1)
    weight : float | None = Field(default=None, ge=0)
    resting_time : float | None = Field(default=None, ge=0)

class plannedSetResponse(BaseModel):
    id : int
    exercise_in_workout_id : int
    set_number : int
    rep_goal : int
    weight : float | None = None
    resting_time : float | None = None

    model_config = ConfigDict(from_attributes=True)

class plannedSetUpdate(BaseModel):
    set_number : int | None = Field(default=None, ge=1)
    rep_goal : int | None = Field(default=None, ge=1)
    weight : float | None = Field(default=None, ge=0)
    resting_time : float | None = Field(default=None, ge=0)
