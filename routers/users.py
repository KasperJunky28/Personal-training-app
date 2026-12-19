from fastapi import APIRouter, HTTPException, status, Depends
from schemas.users_schemas import UserCreate, UserResponse, UserUpdate, UserPut
from schemas.token_schemas import Token
from typing import Annotated
from sqlalchemy import select, func
from database import get_db, AsyncSession
from models import Users_table
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio  import AsyncSession 
from datetime import timedelta
from fastapi.security import OAuth2PasswordRequestForm
from auth import create_access_token, hash_password, oauth2_scheme, verify_access_token, verify_password, current_user
from config import settings

router = APIRouter()

#gets:
@router.get("", response_model=list[UserResponse])
async def get_users(current_user : current_user):
    # users can't see each other, so the list holds only the logged-in user
    return [current_user]

@router.get("/me", response_model=UserResponse)
async def get_current_user(current_user : current_user):
    return current_user

@router.get("/{user_id}" , response_model=UserResponse)
async def get_user(user_id : int, current_user : current_user):

    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not Authorized")

    return current_user

#posts:
@router.post("" , response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(user : UserCreate, db : Annotated[AsyncSession, Depends(get_db)]):
    result = await db.execute(select(Users_table).where(func.lower(Users_table.email) == user.email.lower()))
    existing_user = result.scalars().first()

    if existing_user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User already exists")

    new_user = Users_table(
        first_name = user.first_name,
        last_name = user.last_name,
        email = user.email.lower(),
        password = hash_password(user.password)
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    return new_user

@router.post("/token", response_model=Token)
async def login_for_access_token(form_data : Annotated[OAuth2PasswordRequestForm, Depends()], db: Annotated[AsyncSession, Depends(get_db)]):
    result = await db.execute(select(Users_table).where(func.lower(Users_table.email) == form_data.username.lower()))
    user = result.scalars().first()

    if not user or not verify_password(form_data.password, user.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password", headers={"WWW-Authenticate":"Bearer"})

    access_token_expires = timedelta(minutes=settings.access_token_expire_minutes)
    access_token = create_access_token(data={"sub" : str(user.id)}, expires_delta=access_token_expires)
    return Token(access_token=access_token, token_type="bearer")

#puts:
@router.put("/{user_id}" , response_model=UserResponse)
async def update_user_full(user_id : int,  new_data : UserPut, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not Authorized")


    current_user.first_name = new_data.first_name
    current_user.last_name = new_data.last_name
    #not updating email because is the main validator for an account, we dont want an email to change
        
    await db.commit()
    await db.refresh(current_user)

    return current_user


#patches:
@router.patch("/{user_id}" , response_model=UserResponse)
async def update_user_partial(user_id : int,  new_data : UserUpdate, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not Authorized")

    new_data = new_data.model_dump(exclude_none=True)
    for field, value in new_data.items():
        setattr(current_user, field, value)

    await db.commit()
    await db.refresh(current_user)

    return current_user


#deletes:
@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
#check what happens if you dont add a status code 204
async def delete_user(user_id : int, current_user : current_user, db : Annotated[AsyncSession, Depends(get_db)]):

    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not Authorized")

    await db.delete(current_user)
    await db.commit()
