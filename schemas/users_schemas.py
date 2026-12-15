from pydantic import BaseModel, ConfigDict, Field, EmailStr

class UserCreate(BaseModel):
    first_name : str = Field(min_length=1, max_length=50)
    last_name : str = Field(min_length=1, max_length=50)
    email : EmailStr
    password : str = Field(min_length=8)

class UserResponse(BaseModel):
    id : int = Field(ge=1)
    first_name : str = Field(min_length=1, max_length=50)
    last_name : str = Field(min_length=1, max_length=50)
    email : EmailStr

    model_config = ConfigDict(from_attributes=True)

class UserUpdate(BaseModel):
    first_name : str|None = Field(default=None, min_length=1, max_length=50)
    last_name : str|None = Field(default=None, min_length=1, max_length=50)

class UserPut(BaseModel):
    first_name : str = Field(min_length=1, max_length=50)
    last_name : str = Field(min_length=1, max_length=50)
    