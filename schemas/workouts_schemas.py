from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime

class workoutCreate(BaseModel):
    title : str = Field(min_length=1)
    date : datetime

class workoutResponse(BaseModel):
    id : int = Field(ge=1)
    user_id : int = Field(ge=1)
    title: str = Field(min_length=1)
    date : datetime

    model_config = ConfigDict(from_attributes=True)

class workoutUpdate(BaseModel):
    title : str | None = Field(default=None, min_length=1)
    date : datetime | None = None