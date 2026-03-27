from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from database import get_db
from dependencies import get_current_user
import models
import schemas
from broker import publish, user_channel

router = APIRouter()


def _are_friends(db, user1_id, user2_id) -> bool:
    return db.query(models.Friendship).filter(
        (
            (models.Friendship.user1_id == user1_id) & (models.Friendship.user2_id == user2_id)
        ) | (
            (models.Friendship.user1_id == user2_id) & (models.Friendship.user2_id == user1_id)
        )
    ).first() is not None


def _is_banned_by(db, banner_id, banned_id) -> bool:
    return db.query(models.UserBan).filter(
        models.UserBan.banner_id == banner_id,
        models.UserBan.banned_id == banned_id,
    ).first() is not None


def _get_or_create_personal_chat(db, user1_id, user2_id) -> models.PersonalChat:
    a, b = min(user1_id, user2_id), max(user1_id, user2_id)
    pc = db.query(models.PersonalChat).filter(
        models.PersonalChat.user1_id == a,
        models.PersonalChat.user2_id == b,
    ).first()
    if not pc:
        pc = models.PersonalChat(user1_id=a, user2_id=b)
        db.add(pc)
        db.commit()
        db.refresh(pc)
    return pc


# ── Friends list ──────────────────────────────────────────
@router.get("", response_model=List[schemas.UserPublic])
def list_friends(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    friends = db.query(models.Friendship).filter(
        (models.Friendship.user1_id == current_user.id) |
        (models.Friendship.user2_id == current_user.id)
    ).all()
    result = []
    for f in friends:
        other_id = f.user2_id if f.user1_id == current_user.id else f.user1_id
        other = db.query(models.User).filter(models.User.id == other_id).first()
        if other:
            result.append(schemas.UserPublic(
                id=other.id,
                username=other.username,
                status="offline",  # fetched async by client via presence
            ))
    return result


# ── Friend requests ───────────────────────────────────────
@router.post("/requests")
async def send_friend_request(
    body: schemas.FriendRequestCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    target = db.query(models.User).filter(
        models.User.username == body.username,
        models.User.is_active == True,
    ).first()
    if not target:
        raise HTTPException(404, "User not found")
    if target.id == current_user.id:
        raise HTTPException(400, "Cannot friend yourself")
    if _are_friends(db, current_user.id, target.id):
        raise HTTPException(400, "Already friends")
    if _is_banned_by(db, target.id, current_user.id):
        raise HTTPException(403, "Cannot send request to this user")

    # Check for an existing request record regardless of status
    # (UniqueConstraint on sender_id+receiver_id means we must upsert, not insert)
    existing = db.query(models.FriendRequest).filter(
        models.FriendRequest.sender_id == current_user.id,
        models.FriendRequest.receiver_id == target.id,
    ).first()

    if existing:
        if existing.status == "pending":
            raise HTTPException(400, "Request already sent")
        # Re-use the old row (was rejected/accepted previously) — reset to pending
        existing.status = "pending"
        existing.message = body.message[:256]
        req = existing
    else:
        req = models.FriendRequest(
            sender_id=current_user.id,
            receiver_id=target.id,
            message=body.message[:256],
        )
        db.add(req)

    db.commit()
    db.refresh(req)

    await publish(user_channel(target.id), {
        "type": "friend_request",
        "request": {
            "id": req.id,
            "sender_id": current_user.id,
            "sender_username": current_user.username,
            "message": req.message,
        },
    })
    return {"detail": "Request sent"}


@router.get("/requests/incoming", response_model=List[schemas.FriendRequestOut])
def incoming_requests(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    reqs = db.query(models.FriendRequest).filter(
        models.FriendRequest.receiver_id == current_user.id,
        models.FriendRequest.status == "pending",
    ).all()
    return [
        schemas.FriendRequestOut(
            id=r.id,
            sender_id=r.sender_id,
            sender_username=r.sender.username,
            receiver_id=r.receiver_id,
            message=r.message,
            created_at=r.created_at,
            status=r.status,
        )
        for r in reqs
    ]


@router.post("/requests/{request_id}/accept")
async def accept_request(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    req = db.query(models.FriendRequest).filter(
        models.FriendRequest.id == request_id,
        models.FriendRequest.receiver_id == current_user.id,
        models.FriendRequest.status == "pending",
    ).first()
    if not req:
        raise HTTPException(404, "Request not found")

    req.status = "accepted"
    a, b = min(req.sender_id, current_user.id), max(req.sender_id, current_user.id)
    if not db.query(models.Friendship).filter(
        models.Friendship.user1_id == a,
        models.Friendship.user2_id == b,
    ).first():
        db.add(models.Friendship(user1_id=a, user2_id=b))

    # Ensure personal chat exists
    _get_or_create_personal_chat(db, req.sender_id, current_user.id)
    db.commit()

    await publish(user_channel(req.sender_id), {
        "type": "friend_request_accepted",
        "by_user_id": current_user.id,
        "by_username": current_user.username,
    })
    return {"detail": "Accepted"}


@router.post("/requests/{request_id}/reject")
def reject_request(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    req = db.query(models.FriendRequest).filter(
        models.FriendRequest.id == request_id,
        models.FriendRequest.receiver_id == current_user.id,
        models.FriendRequest.status == "pending",
    ).first()
    if not req:
        raise HTTPException(404, "Request not found")
    req.status = "rejected"
    db.commit()
    return {"detail": "Rejected"}


# ── Remove friend ─────────────────────────────────────────
@router.delete("/{user_id}")
def remove_friend(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    f = db.query(models.Friendship).filter(
        (
            (models.Friendship.user1_id == current_user.id) & (models.Friendship.user2_id == user_id)
        ) | (
            (models.Friendship.user1_id == user_id) & (models.Friendship.user2_id == current_user.id)
        )
    ).first()
    if not f:
        raise HTTPException(404, "Not friends")
    db.delete(f)
    db.commit()
    return {"detail": "Removed"}


# ── User ban ──────────────────────────────────────────────
@router.post("/ban/{user_id}")
def ban_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if user_id == current_user.id:
        raise HTTPException(400, "Cannot ban yourself")
    target = db.query(models.User).filter(models.User.id == user_id).first()
    if not target:
        raise HTTPException(404, "User not found")
    if not _is_banned_by(db, current_user.id, user_id):
        db.add(models.UserBan(banner_id=current_user.id, banned_id=user_id))

    # Remove friendship if exists
    f = db.query(models.Friendship).filter(
        (
            (models.Friendship.user1_id == current_user.id) & (models.Friendship.user2_id == user_id)
        ) | (
            (models.Friendship.user1_id == user_id) & (models.Friendship.user2_id == current_user.id)
        )
    ).first()
    if f:
        db.delete(f)

    db.commit()
    return {"detail": "Banned"}


@router.delete("/ban/{user_id}")
def unban_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    ban = db.query(models.UserBan).filter(
        models.UserBan.banner_id == current_user.id,
        models.UserBan.banned_id == user_id,
    ).first()
    if not ban:
        raise HTTPException(404, "Ban not found")
    db.delete(ban)
    db.commit()
    return {"detail": "Unbanned"}


@router.get("/bans/mine")
def my_bans(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    bans = db.query(models.UserBan).filter(models.UserBan.banner_id == current_user.id).all()
    return [{"user_id": b.banned_id, "username": b.banned.username} for b in bans]


# ── Personal chats ────────────────────────────────────────
@router.get("/chats", response_model=List[schemas.PersonalChatOut])
def list_personal_chats(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    chats = db.query(models.PersonalChat).filter(
        (models.PersonalChat.user1_id == current_user.id) |
        (models.PersonalChat.user2_id == current_user.id)
    ).all()
    result = []
    for pc in chats:
        other_id = pc.user2_id if pc.user1_id == current_user.id else pc.user1_id
        other = db.query(models.User).filter(models.User.id == other_id).first()
        if not other:
            continue
        uc = db.query(models.UnreadCount).filter(
            models.UnreadCount.user_id == current_user.id,
            models.UnreadCount.personal_chat_id == pc.id,
        ).first()
        result.append(schemas.PersonalChatOut(
            id=pc.id,
            other_user_id=other.id,
            other_username=other.username,
            other_status="offline",  # fetched async by client via presence
            unread_count=uc.count if uc else 0,
        ))
    return result


@router.post("/chats/{chat_id}/read")
def mark_dm_read(
    chat_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Accept either a personal_chat_id (new) or falls back gracefully."""
    pc = db.query(models.PersonalChat).filter(
        models.PersonalChat.id == chat_id,
        (models.PersonalChat.user1_id == current_user.id) |
        (models.PersonalChat.user2_id == current_user.id),
    ).first()
    if pc:
        uc = db.query(models.UnreadCount).filter(
            models.UnreadCount.user_id == current_user.id,
            models.UnreadCount.personal_chat_id == pc.id,
        ).first()
        if uc:
            uc.count = 0
            db.commit()
    return {"detail": "Marked read"}
