from fastapi import Depends, HTTPException, status, Header, Request
from sqlalchemy.orm import Session
from typing import Optional

from database import get_db
from auth_utils import decode_token
import models


def _extract_token(authorization: Optional[str] = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    return authorization[7:]


def get_current_user(
    token: str = Depends(_extract_token),
    db: Session = Depends(get_db),
) -> models.User:
    user_id = decode_token(token)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    # Verify the session exists in the DB
    session = db.query(models.Session).filter(models.Session.token == token).first()
    if session is None:
        raise HTTPException(status_code=401, detail="Session not found or logged out")

    user = db.query(models.User).filter(models.User.id == user_id, models.User.is_active == True).first()
    if user is None:
        raise HTTPException(status_code=401, detail="User not found or deactivated")

    # Update last_active
    from datetime import datetime, timezone
    session.last_active = datetime.now(timezone.utc)
    db.commit()

    return user


def get_current_token(
    token: str = Depends(_extract_token),
) -> str:
    return token
