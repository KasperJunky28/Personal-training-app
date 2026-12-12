from pydantic import BaseModel, ConfigDict, Field

class ExerciseCreate(BaseModel):
    title : str = Field(min_length=1)
    body_part : str = Field(min_length=1)

class ExerciseResponse(BaseModel):
    id : int
    title : str = Field(min_length=1)
    body_part : str = Field(min_length=1)
    user_id : int | None = None

    model_config = ConfigDict(from_attributes=True)

class ExerciseUpdate(BaseModel):
    title : str | None = Field(default=None ,min_length=1)
    body_part : str | None = Field(default=None, min_length=1)