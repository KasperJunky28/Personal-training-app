from pydantic import BaseModel, ConfigDict, Field

class workoutCreate(BaseModel):
    title : str = Field(min_length=1)

class workoutResponse(BaseModel):
    id : int = Field(ge=1)
    user_id : int = Field(ge=1)
    title: str = Field(min_length=1)

    model_config = ConfigDict(from_attributes=True)

class workoutUpdate(BaseModel):
    title : str | None = Field(default=None, min_length=1)