from typing import Annotated
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

def no_duplicate_days(days : list[int]) -> list[int]:
    if len(set(days)) != len(days):
        raise ValueError("the same day can't be added twice")
    return sorted(days)

# 0 = Sunday ... 6 = Saturday
Weekday = Annotated[int, Field(ge=0, le=6)]
# A list of weekdays with no duplicates, always returned sorted (Sunday first)
Days = Annotated[list[Weekday], AfterValidator(no_duplicate_days)]

class workoutCreate(BaseModel):
    title : str = Field(min_length=1)
    days : Days = []

class workoutResponse(BaseModel):
    id : int = Field(ge=1)
    user_id : int = Field(ge=1)
    title: str = Field(min_length=1)
    days : list[int]

    model_config = ConfigDict(from_attributes=True)

    # workout.days in the database is a list of workout_days_table rows; the API returns just their numbers
    @field_validator("days", mode="before")
    @classmethod
    def days_as_numbers(cls, days):
        return [getattr(day, "weekday", day) for day in days]

class workoutUpdate(BaseModel):
    title : str | None = Field(default=None, min_length=1)
    # None (or left out) = keep the current days; a list (even an empty one) replaces them
    days : Days | None = None
