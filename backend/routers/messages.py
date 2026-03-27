from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, timezone

from database import get_db
from dependencies import get_current_user
import models
import schemas
from broker import publish, room_channel, dm_channel

router = APIRouter()


def _serialize_message(msg: models.Message, db: Session) -> schemas.MessageOut:
    reply_content = None
    reply_sender = None
    if msg.reply_to_id and msg.reply_to:
        reply_content = msg.reply_to.content if not msg.reply_to.is_deleted else "[deleted]"
        reply_sender = msg.reply_to.sender.username if msg.reply_to.sender else "[deleted]"

    return schemas.MessageOut(
        id=msg.id,
        content=msg.content if not msg.is_deleted else "",
        sender_id=msg.sender_id,
        sender_username=msg.sender.username if msg.sender else "[deleted]",
        room_id=msg.room_id,
        personal_chat_id=msg.personal_chat_id,
        reply_to_id=msg.reply_to_id,
        reply_to_content=reply_content,
        reply_to_sender=reply_sender,
        created_at=msg.created_at,
        edited_at=msg.edited_at,
        is_deleted=msg.is_deleted,
        attachments=[
            schemas.AttachmentOut(
                id=a.id,
                original_name=a.original_name,
                file_size=a.file_size,
                mime_type=a.mime_type,
                comment=a.comment,
            )
            for a in msg.attachments
        ],
    )


def _can_access_room(db, room_id, user_id) -> bool:
    return db.query(models.RoomMember).filter(
        models.RoomMember.room_id == room_id,
        models.RoomMember.user_id == user_id,
    ).first() is not None


def _can_access_pc(db, pc_id, user_id) -> bool:
    pc = db.query(models.PersonalChat).filter(models.PersonalChat.id == pc_id).first()
    return pc and (pc.user1_id == user_id or pc.user2_id == user_id)


def _check_can_message(db: Session, user_id: int, other_id: int):
    friendship = db.query(models.Friendship).filter(
        ((models.Friendship.user1_id == user_id) & (models.Friendship.user2_id == other_id)) |
        ((models.Friendship.user1_id == other_id) & (models.Friendship.user2_id == user_id))
    ).first()
    if not friendship:
        raise HTTPException(403, "You must be friends to message this user")

    ban = db.query(models.UserBan).filter(
        ((models.UserBan.banner_id == user_id) & (models.UserBan.banned_id == other_id)) |
        ((models.UserBan.banner_id == other_id) & (models.UserBan.banned_id == user_id))
    ).first()
    if ban:
        raise HTTPException(403, "Messaging blocked due to a ban")


async def _persist_and_publish(msg: models.Message, db: Session):
    """
    Commit message to DB, then publish to Redis channel.
    Recipients subscribe to these channels via WebSocket and receive
    the message asynchronously — the HTTP handler does not wait for delivery.
    """
    # 1. Increment unread counts in DB
    if msg.room_id:
        members = db.query(models.RoomMember).filter(
            models.RoomMember.room_id == msg.room_id
        ).all()
        recipient_ids = {m.user_id for m in members} - {msg.sender_id}
        channel = room_channel(msg.room_id)
    elif msg.personal_chat_id:
        pc = msg.personal_chat
        recipient_ids = {pc.user1_id, pc.user2_id} - {msg.sender_id}
        channel = dm_channel(msg.personal_chat_id)
    else:
        return

    for uid in recipient_ids:
        if msg.room_id:
            uc = db.query(models.UnreadCount).filter(
                models.UnreadCount.user_id == uid,
                models.UnreadCount.room_id == msg.room_id,
            ).first()
            if not uc:
                uc = models.UnreadCount(user_id=uid, room_id=msg.room_id, count=0)
                db.add(uc)
            uc.count += 1
        elif msg.personal_chat_id:
            uc = db.query(models.UnreadCount).filter(
                models.UnreadCount.user_id == uid,
                models.UnreadCount.personal_chat_id == msg.personal_chat_id,
            ).first()
            if not uc:
                uc = models.UnreadCount(user_id=uid, personal_chat_id=msg.personal_chat_id, count=0)
                db.add(uc)
            uc.count += 1
    db.commit()

    # 2. Publish to Redis — delivery is decoupled from DB write
    serialized = _serialize_message(msg, db)
    await publish(channel, {"type": "new_message", "message": serialized.model_dump(mode="json")})


# ── Send ──────────────────────────────────────────────────
@router.post("", response_model=schemas.MessageOut)
async def send_message(
    body: schemas.SendMessageRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if not body.room_id and not body.personal_chat_id:
        raise HTTPException(400, "Provide room_id or personal_chat_id")

    if body.room_id:
        if not _can_access_room(db, body.room_id, current_user.id):
            raise HTTPException(403, "Not a member of this room")

    if body.personal_chat_id:
        if not _can_access_pc(db, body.personal_chat_id, current_user.id):
            raise HTTPException(403, "Not a participant")
        pc = db.query(models.PersonalChat).filter(models.PersonalChat.id == body.personal_chat_id).first()
        other_id = pc.user2_id if pc.user1_id == current_user.id else pc.user1_id
        _check_can_message(db, current_user.id, other_id)

    msg = models.Message(
        content=body.content,
        sender_id=current_user.id,
        room_id=body.room_id,
        personal_chat_id=body.personal_chat_id,
        reply_to_id=body.reply_to_id,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)

    # Publish to Redis (non-blocking — returns immediately after enqueue)
    await _persist_and_publish(msg, db)
    return _serialize_message(msg, db)


# ── History (paginated) ───────────────────────────────────
@router.get("", response_model=List[schemas.MessageOut])
def get_messages(
    room_id: Optional[int] = Query(None),
    personal_chat_id: Optional[int] = Query(None),
    before_id: Optional[int] = Query(None),
    limit: int = Query(50, le=100),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if not room_id and not personal_chat_id:
        raise HTTPException(400, "Provide room_id or personal_chat_id")

    if room_id:
        if not _can_access_room(db, room_id, current_user.id):
            raise HTTPException(403, "Not a member")
        query = db.query(models.Message).filter(models.Message.room_id == room_id)
    else:
        if not _can_access_pc(db, personal_chat_id, current_user.id):
            raise HTTPException(403, "Not a participant")
        query = db.query(models.Message).filter(models.Message.personal_chat_id == personal_chat_id)

    if before_id:
        query = query.filter(models.Message.id < before_id)

    messages = query.order_by(models.Message.id.desc()).limit(limit).all()
    messages.reverse()
    return [_serialize_message(m, db) for m in messages]


# ── Edit ──────────────────────────────────────────────────
@router.patch("/{message_id}", response_model=schemas.MessageOut)
async def edit_message(
    message_id: int,
    body: schemas.EditMessageRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    msg = db.query(models.Message).filter(models.Message.id == message_id).first()
    if not msg:
        raise HTTPException(404)
    if msg.sender_id != current_user.id:
        raise HTTPException(403, "Can only edit your own messages")
    if msg.is_deleted:
        raise HTTPException(400, "Cannot edit deleted message")

    msg.content = body.content
    msg.edited_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(msg)

    serialized = _serialize_message(msg, db)
    payload = {"type": "message_edited", "message": serialized.model_dump(mode="json")}

    if msg.room_id:
        await publish(room_channel(msg.room_id), payload)
    elif msg.personal_chat_id:
        await publish(dm_channel(msg.personal_chat_id), payload)

    return serialized


# ── Delete ────────────────────────────────────────────────
@router.delete("/{message_id}")
async def delete_message(
    message_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    msg = db.query(models.Message).filter(models.Message.id == message_id).first()
    if not msg:
        raise HTTPException(404)

    can_delete = msg.sender_id == current_user.id
    if not can_delete and msg.room_id:
        m = db.query(models.RoomMember).filter(
            models.RoomMember.room_id == msg.room_id,
            models.RoomMember.user_id == current_user.id,
        ).first()
        can_delete = m and m.is_admin

    if not can_delete:
        raise HTTPException(403, "Cannot delete this message")

    msg.is_deleted = True
    msg.content = ""
    db.commit()

    payload = {
        "type": "message_deleted",
        "message_id": message_id,
        "room_id": msg.room_id,
        "personal_chat_id": msg.personal_chat_id,
    }
    if msg.room_id:
        await publish(room_channel(msg.room_id), payload)
    elif msg.personal_chat_id:
        await publish(dm_channel(msg.personal_chat_id), payload)

    return {"detail": "Deleted"}
