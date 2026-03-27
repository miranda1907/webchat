import os
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user
import models
from config import UPLOAD_DIR
from security import validate_upload, sanitize_filename
from auth_utils import decode_token

router = APIRouter()
os.makedirs(UPLOAD_DIR, exist_ok=True)

SAFE_INLINE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}


def _check_access(db: Session, message: models.Message, user_id: int) -> bool:
    if message.room_id:
        return db.query(models.RoomMember).filter(
            models.RoomMember.room_id == message.room_id,
            models.RoomMember.user_id == user_id,
        ).first() is not None
    if message.personal_chat_id:
        pc = message.personal_chat
        return pc.user1_id == user_id or pc.user2_id == user_id
    return False


def _resolve_user(request: Request, token_query: Optional[str], db: Session) -> Optional[models.User]:
    """
    Accept auth from either:
      - Authorization: Bearer <token>  header  (axios API calls)
      - ?token=<token>                 query param (<img src> / <a href> in browser)
    """
    token = token_query
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:]
    if not token:
        return None
    user_id = decode_token(token)
    if not user_id:
        return None
    session = db.query(models.Session).filter(models.Session.token == token).first()
    if not session:
        return None
    return db.query(models.User).filter(
        models.User.id == user_id, models.User.is_active == True
    ).first()


@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    message_id: int = Form(...),
    comment: str = Form(""),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    msg = db.query(models.Message).filter(
        models.Message.id == message_id,
        models.Message.sender_id == current_user.id,
    ).first()
    if not msg:
        raise HTTPException(404, "Message not found or not yours")

    data = await file.read()
    original_name = sanitize_filename(file.filename or "file")
    mime_type, error = validate_upload(data, original_name)
    if error:
        raise HTTPException(400, error)

    ext = os.path.splitext(original_name)[1].lower()
    safe_exts = {
        ".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf", ".txt",
        ".doc", ".docx", ".xls", ".xlsx", ".zip", ".tar", ".gz",
        ".mp3", ".ogg", ".mp4", ".webm",
    }
    stored_name = f"{uuid.uuid4().hex}{ext if ext in safe_exts else '.bin'}"
    path = os.path.join(UPLOAD_DIR, stored_name)
    with open(path, "wb") as f:
        f.write(data)

    att = models.Attachment(
        message_id=message_id,
        stored_name=stored_name,
        original_name=original_name,
        file_size=len(data),
        mime_type=mime_type,
        comment=comment[:256],
    )
    db.add(att)
    db.commit()
    db.refresh(att)

    # Re-broadcast the message so all clients see the new attachment immediately
    from routers.messages import _serialize_message
    from broker import publish, room_channel, dm_channel
    refreshed = db.query(models.Message).filter(models.Message.id == message_id).first()
    if refreshed:
        payload = {
            "type": "message_updated",
            "message": _serialize_message(refreshed, db).model_dump(mode="json"),
        }
        if refreshed.room_id:
            await publish(room_channel(refreshed.room_id), payload)
        elif refreshed.personal_chat_id:
            await publish(dm_channel(refreshed.personal_chat_id), payload)

    return {
        "id": att.id,
        "original_name": att.original_name,
        "file_size": att.file_size,
        "mime_type": att.mime_type,
        "comment": att.comment,
    }


@router.get("/{attachment_id}")
def download_file(
    attachment_id: int,
    request: Request,
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """
    Serve attachment file.
    Auth accepted via:
      - Authorization: Bearer <token>  header  (programmatic/axios requests)
      - ?token=<token>                 query   (<img src="/api/files/1?token=xxx">)
    """
    user = _resolve_user(request, token, db)
    if not user:
        raise HTTPException(401, "Not authenticated")

    att = db.query(models.Attachment).filter(models.Attachment.id == attachment_id).first()
    if not att:
        raise HTTPException(404, "File not found")

    if not _check_access(db, att.message, user.id):
        raise HTTPException(403, "No access to this file")

    path = os.path.join(UPLOAD_DIR, att.stored_name)
    if not os.path.exists(path):
        raise HTTPException(404, "File missing from storage")

    headers = {"X-Content-Type-Options": "nosniff"}
    if att.mime_type not in SAFE_INLINE_TYPES:
        # Force download for non-images to prevent XSS
        headers["Content-Disposition"] = f'attachment; filename="{att.original_name}"'

    return FileResponse(path, media_type=att.mime_type, headers=headers)

@router.post("/avatar")
async def upload_avatar(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Upload or replace user avatar (images only, max 3 MB)."""
    data = await file.read()
    original_name = sanitize_filename(file.filename or "avatar.jpg")
    mime_type, error = validate_upload(data, original_name)
    if error:
        raise HTTPException(400, error)
    if not mime_type.startswith("image/"):
        raise HTTPException(400, "Only images are allowed for avatars")

    import uuid
    ext = os.path.splitext(original_name)[1].lower() or ".jpg"
    stored_name = f"avatar_{current_user.id}_{uuid.uuid4().hex[:8]}{ext}"
    path = os.path.join(UPLOAD_DIR, stored_name)

    # Delete old avatar if exists
    if current_user.avatar_stored_name:
        old_path = os.path.join(UPLOAD_DIR, current_user.avatar_stored_name)
        try:
            if os.path.exists(old_path):
                os.remove(old_path)
        except OSError:
            pass

    with open(path, "wb") as f:
        f.write(data)

    current_user.avatar_stored_name = stored_name
    db.commit()

    return {"avatar_url": f"/api/files/avatar/{current_user.id}"}


@router.get("/avatar/{user_id}")
def get_avatar(
    user_id: int,
    request: Request,
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Serve user avatar. Auth required (same token-in-query support as file downloads)."""
    user = _resolve_user(request, token, db)
    if not user:
        raise HTTPException(401, "Not authenticated")

    target = db.query(models.User).filter(
        models.User.id == user_id, models.User.is_active == True
    ).first()
    if not target or not target.avatar_stored_name:
        raise HTTPException(404, "No avatar")

    path = os.path.join(UPLOAD_DIR, target.avatar_stored_name)
    if not os.path.exists(path):
        raise HTTPException(404, "Avatar file missing")

    return FileResponse(path, media_type="image/jpeg",
                        headers={"Cache-Control": "max-age=3600"})
