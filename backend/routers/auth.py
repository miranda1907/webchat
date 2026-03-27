from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from slowapi import Limiter
from slowapi.util import get_remote_address

from database import get_db
from dependencies import get_current_user, get_current_token
import models
import schemas
from auth_utils import hash_password, verify_password, create_access_token
from config import RATE_LIMIT_LOGIN, RATE_LIMIT_REGISTER, RATE_LIMIT_RESET

router = APIRouter()
limiter = Limiter(key_func=get_remote_address)


@router.post("/register", response_model=schemas.TokenResponse)
@limiter.limit(RATE_LIMIT_REGISTER)
def register(body: schemas.RegisterRequest, request: Request, db: Session = Depends(get_db)):
    if db.query(models.User).filter(models.User.email == body.email).first():
        raise HTTPException(400, "Email already in use")
    if db.query(models.User).filter(models.User.username == body.username).first():
        raise HTTPException(400, "Username already taken")

    user = models.User(
        email=body.email,
        username=body.username,
        hashed_password=hash_password(body.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id)
    session = models.Session(
        user_id=user.id,
        token=token,
        ip_address=request.client.host if request.client else "",
        user_agent=request.headers.get("user-agent", "")[:512],
    )
    db.add(session)
    db.commit()
    return {"access_token": token}


@router.post("/login", response_model=schemas.TokenResponse)
@limiter.limit(RATE_LIMIT_LOGIN)
def login(body: schemas.LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == body.email).first()
    if not user or not verify_password(body.password, user.hashed_password):
        raise HTTPException(401, "Invalid credentials")
    if not user.is_active:
        raise HTTPException(403, "Account disabled")

    token = create_access_token(user.id)
    session = models.Session(
        user_id=user.id,
        token=token,
        ip_address=request.client.host if request.client else "",
        user_agent=request.headers.get("user-agent", "")[:512],
    )
    db.add(session)
    db.commit()
    return {"access_token": token}


@router.post("/logout")
def logout(
    token: str = Depends(get_current_token),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    db.query(models.Session).filter(models.Session.token == token).delete()
    db.commit()
    return {"detail": "Logged out"}


@router.get("/me", response_model=schemas.UserOut)
async def me(
    current_user: models.User = Depends(get_current_user),
):
    from presence import get_status
    status = await get_status(current_user.id)
    return schemas.UserOut(
        id=current_user.id,
        username=current_user.username,
        email=current_user.email,
        created_at=current_user.created_at,
        status=status,
        display_name=current_user.display_name or "",
        bio=current_user.bio or "",
        status_message=current_user.status_message or "",
        avatar_url=f"/api/files/avatar/{current_user.id}" if current_user.avatar_stored_name else None,
        manual_status=current_user.manual_status,
    )


@router.patch("/profile", response_model=schemas.UserOut)
async def update_profile(
    body: schemas.UpdateProfileRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from presence import get_status, set_manual_status
    if body.display_name is not None:
        current_user.display_name = body.display_name.strip()
    if body.bio is not None:
        current_user.bio = body.bio.strip()
    if body.status_message is not None:
        current_user.status_message = body.status_message.strip()
    if body.manual_status is not None or "manual_status" in body.model_fields_set:
        current_user.manual_status = body.manual_status or None
        await set_manual_status(current_user.id, current_user.manual_status)
    db.commit()
    status = await get_status(current_user.id)
    return schemas.UserOut(
        id=current_user.id,
        username=current_user.username,
        email=current_user.email,
        created_at=current_user.created_at,
        status=status,
        display_name=current_user.display_name or "",
        bio=current_user.bio or "",
        status_message=current_user.status_message or "",
        avatar_url=f"/api/files/avatar/{current_user.id}" if current_user.avatar_stored_name else None,
        manual_status=current_user.manual_status,
    )


@router.get("/sessions", response_model=list[schemas.SessionOut])
def list_sessions(
    token: str = Depends(get_current_token),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sessions = db.query(models.Session).filter(
        models.Session.user_id == current_user.id
    ).all()
    return [
        schemas.SessionOut(
            id=s.id,
            ip_address=s.ip_address,
            user_agent=s.user_agent,
            created_at=s.created_at,
            last_active=s.last_active,
            is_current=(s.token == token),
        )
        for s in sessions
    ]


@router.delete("/sessions/{session_id}")
def revoke_session(
    session_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = db.query(models.Session).filter(
        models.Session.id == session_id,
        models.Session.user_id == current_user.id,
    ).first()
    if not session:
        raise HTTPException(404, "Session not found")
    db.delete(session)
    db.commit()
    return {"detail": "Session revoked"}


@router.post("/change-password")
def change_password(
    body: schemas.ChangePasswordRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(body.old_password, current_user.hashed_password):
        raise HTTPException(400, "Old password incorrect")
    current_user.hashed_password = hash_password(body.new_password)
    db.commit()
    return {"detail": "Password changed"}


@router.post("/reset-password")
@limiter.limit(RATE_LIMIT_RESET)
def reset_password(body: schemas.ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    """
    Password reset requires BOTH username AND email to match.
    This prevents account takeover by someone who only knows the username.
    No email sending required — identity is verified by the email+username pair.
    """
    if len(body.new_password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    # Must match both username AND email — two-factor identity check
    user = db.query(models.User).filter(
        models.User.username == body.username,
        models.User.email == body.email,
        models.User.is_active == True,
    ).first()
    if not user:
        # Generic message — don't reveal whether username or email was wrong
        raise HTTPException(400, "No account found with that username and email combination")
    user.hashed_password = hash_password(body.new_password)
    db.commit()
    return {"detail": "Password reset successfully"}


@router.delete("/account")
async def delete_account(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    import os
    from config import UPLOAD_DIR

    # Handle owned rooms: transfer to admin or delete if no other members
    for room in list(current_user.owned_rooms):
        # Try to find another admin to transfer ownership to
        other_admin = db.query(models.RoomMember).filter(
            models.RoomMember.room_id == room.id,
            models.RoomMember.user_id != current_user.id,
            models.RoomMember.is_admin == True,
        ).first()

        if other_admin:
            # Transfer ownership — room survives
            room.owner_id = other_admin.user_id
            db.flush()
        else:
            # No admin to transfer to — delete room and all its files
            for msg in room.messages:
                for att in msg.attachments:
                    try:
                        os.remove(os.path.join(UPLOAD_DIR, att.stored_name))
                    except OSError:
                        pass
            db.delete(room)

    # Delete user avatar from disk
    if current_user.avatar_stored_name:
        try:
            os.remove(os.path.join(UPLOAD_DIR, current_user.avatar_stored_name))
        except OSError:
            pass

    db.delete(current_user)
    db.commit()
    return {"detail": "Account deleted"}
