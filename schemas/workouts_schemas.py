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

# ---- the exercises the page sends when it saves a workout. There are no position or set numbers:
# ---- the order of each list decides them (the first one is 1).

class workoutSetSave(BaseModel):
    """One planned set."""
    rep_goal : int = Field(ge=1)
    weight : float | None = Field(default=None, ge=0)         # none = bodyweight
    resting_time : float | None = Field(default=None, ge=0)   # none = no rest timer

class workoutExerciseSave(BaseModel):
    """One exercise in the workout, with all its planned sets."""
    # the slot id, for an exercise that is already in the workout ("last time" depends on it); left out = a new one
    id : int | None = Field(default=None, ge=1)
    exercise_id : int = Field(ge=1)
    # no default on purpose: forgetting it is an error (422), and doesn't remove the sets
    planned_sets : list[workoutSetSave]

def no_duplicate_ids(exercises : list[workoutExerciseSave]) -> list[workoutExerciseSave]:
    ids = [exercise.id for exercise in exercises if exercise.id is not None]
    if len(set(ids)) != len(ids):
        raise ValueError("the same exercise id can't be listed twice")
    return exercises

WorkoutExercises = Annotated[list[workoutExerciseSave], AfterValidator(no_duplicate_ids)]


class workoutCreate(BaseModel):
    title : str = Field(min_length=1)
    days : Days = []
    weight_unit : WeightUnit = "kg"
    exercises : WorkoutExercises = []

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
    # works like days: None (or left out) = keep, a list = the workout's exercises from now on
    exercises : WorkoutExercises | None = None

# ---- the whole workout in one response (get, create and update a workout)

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
