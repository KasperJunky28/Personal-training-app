from typing import Annotated, Literal
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator
from schemas.exercises_schemas import ExerciseResponse
from schemas.planned_sets_schemas import plannedSetResponse

def no_duplicate_days(days : list[int]) -> list[int]:
    if len(set(days)) != len(days):
        raise ValueError("the same day can't be added twice")
    return sorted(days)

# 0 = Sunday ... 6 = Saturday
Weekday = Annotated[int, Field(ge=0, le=6)]
# A list of weekdays with no duplicates, always returned sorted (Sunday first)
Days = Annotated[list[Weekday], AfterValidator(no_duplicate_days)]

# What a workout's weights are written in. Any other text is refused (422).
WeightUnit = Literal["kg", "lbs"]

class workoutCreate(BaseModel):
    title : str = Field(min_length=1)
    days : Days = []
    weight_unit : WeightUnit = "kg"

class workoutResponse(BaseModel):
    id : int = Field(ge=1)
    user_id : int = Field(ge=1)
    title: str = Field(min_length=1)
    days : list[int]
    weight_unit : WeightUnit

    model_config = ConfigDict(from_attributes=True)

    # workout.days in the database is a list of workout_days_table rows; the API returns just their numbers
    @field_validator("days", mode="before")
    @classmethod
    def days_as_numbers(cls, days):
        return [getattr(day, "weekday", day) for day in days]

class workoutListItem(workoutResponse):
    """One workout in the list on My workouts."""
    exercise_count : int

class workoutUpdate(BaseModel):
    title : str | None = Field(default=None, min_length=1)
    # None (or left out) = keep the current days; a list (even an empty one) replaces them
    days : Days | None = None
    # refused with 409 once the workout has a session
    weight_unit : WeightUnit | None = None

# ---- the whole workout in one response (GET /workouts/{id})

class workoutExerciseFull(BaseModel):
    """One exercise in the workout, with the exercise's details and its planned sets."""
    id : int                      # the exercise-in-workout id (used by /workout-exercises/{id} routes)
    placement_in_workout : int
    exercise : ExerciseResponse
    planned_sets : list[plannedSetResponse]

    model_config = ConfigDict(from_attributes=True)

class workoutFullResponse(workoutResponse):
    # read from workout.exercises_in_workout, returned as "exercises"
    exercises : list[workoutExerciseFull] = Field(validation_alias="exercises_in_workout")
    # true once the workout has a session: the editor then shows the unit without letting you change it
    weight_unit_locked : bool
