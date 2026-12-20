from datetime import UTC, datetime
from typing import Annotated
from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict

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
    started_at : UtcDatetime
    finished_at : UtcDatetime | None = None

    model_config = ConfigDict(from_attributes=True)

class sessionFinish(BaseModel):
    # optional: when the session really ended (for a session you forgot to finish).
    # Must include a timezone ("...Z" or "+02:00"). Left out = now.
    finished_at : AwareDatetime | None = None
