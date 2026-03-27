from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List

from database import get_db
from dependencies import get_current_user
import models
import schemas
from presence import get_status

router = APIRouter()


@router.get("/search", response_model=List[schemas.UserPublic])
async def search_users(
    q: str = Query(..., min_length=1, max_length=50),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    users = (
        db.query(models.User)
        .filter(
            models.User.username.ilike(f"%{q}%"),
            models.User.is_active == True,
            models.User.id != current_user.id,
        )
        .limit(20)
        .all()
    )
    result = []
    for u in users:
        result.append(schemas.UserPublic(
            id=u.id,
            username=u.username,
            status=await get_status(u.id),
        ))
    return result


@router.get("/{user_id}", response_model=schemas.UserPublic)
async def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    user = db.query(models.User).filter(
        models.User.id == user_id, models.User.is_active == True
    ).first()
    if not user:
        raise HTTPException(404, "User not found")
    return schemas.UserPublic(
        id=user.id,
        username=user.username,
        status=await get_status(user.id),
    )
