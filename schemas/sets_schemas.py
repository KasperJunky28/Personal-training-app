from pydantic import BaseModel, ConfigDict, Field

class setCreate(BaseModel):
    set_number : int = Field(ge=1)
    resting_time : float | None = Field(default=None, ge=0)
    weight : float | None = Field(default=None, ge=0)
    reps : int = Field(ge=1)
    rep_goal : int = Field(ge=1)

class setResponse(BaseModel):
    id : int 
    exercise_in_workout_id : int
    set_number : int
    resting_time : float | None = None
    weight : float | None = None
    reps : int
    rep_goal : int

    model_config = ConfigDict(from_attributes=True)

class setUpdate(BaseModel):
    set_number : int | None = Field(default=None, ge=1)
    resting_time : float | None = Field(default=None, ge=0)
    weight : float | None = Field(default=None, ge=0)
    reps : int | None = Field(default=None, ge=1)
    rep_goal : int | None = Field(default=None, ge=1)