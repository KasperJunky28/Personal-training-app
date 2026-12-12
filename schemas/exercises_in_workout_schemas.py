from pydantic import BaseModel, ConfigDict, Field

class exercise_in_workout_Create(BaseModel):
    exercise_id : int = Field(ge=1)
    placement_in_workout : int = Field(ge=1)

class exercise_in_workout_response(BaseModel):
    id : int
    workout_id : int
    exercise_id : int
    placement_in_workout : int

    model_config = ConfigDict(from_attributes=True)

class exercise_in_workout_update(BaseModel):
    placement_in_workout : int | None = Field(default=None, ge=1)