from typing import Annotated
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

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

def no_duplicate_slots(slot_ids : list[int]) -> list[int]:
    if len(set(slot_ids)) != len(slot_ids):
        raise ValueError("the same exercise can't be listed twice")
    return slot_ids

class workoutOrder(BaseModel):
    # the workout's exercise slot ids, in the new order (the first one gets position 1)
    slot_ids : Annotated[list[Annotated[int, Field(ge=1)]], AfterValidator(no_duplicate_slots)]
