from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List, Optional

from database import get_db
from dependencies import get_current_user
import models
import schemas
from broker import publish, user_channel

router = APIRouter()


def _is_member(db, room_id, user_id) -> Optional[models.RoomMember]:
    return db.query(models.RoomMember).filter(
        models.RoomMember.room_id == room_id,
        models.RoomMember.user_id == user_id,
    ).first()


def _is_banned(db, room_id, user_id) -> bool:
    return db.query(models.RoomBan).filter(
        models.RoomBan.room_id == room_id,
        models.RoomBan.user_id == user_id,
    ).first() is not None


def _room_out(room: models.Room, user_id: int, db: Session) -> schemas.RoomOut:
    member_count = db.query(models.RoomMember).filter(models.RoomMember.room_id == room.id).count()
    membership = _is_member(db, room.id, user_id)
    unread = db.query(models.UnreadCount).filter(
        models.UnreadCount.user_id == user_id,
        models.UnreadCount.room_id == room.id,
    ).first()
    return schemas.RoomOut(
        id=room.id,
        name=room.name,
        description=room.description,
        is_public=room.is_public,
        owner_id=room.owner_id,
        created_at=room.created_at,
        member_count=member_count,
        unread_count=unread.count if unread else 0,
        is_admin=membership.is_admin if membership else False,
    )


# ── Catalog ───────────────────────────────────────────────
@router.get("/catalog", response_model=List[schemas.RoomOut])
def catalog(
    q: str = Query(""),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    query = db.query(models.Room).filter(models.Room.is_public == True)
    if q:
        query = query.filter(models.Room.name.ilike(f"%{q}%"))
    rooms = query.order_by(models.Room.name).limit(100).all()
    return [_room_out(r, current_user.id, db) for r in rooms]


# ── My rooms ──────────────────────────────────────────────
@router.get("/mine", response_model=List[schemas.RoomOut])
def my_rooms(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    memberships = (
        db.query(models.RoomMember)
        .filter(models.RoomMember.user_id == current_user.id)
        .all()
    )
    return [_room_out(m.room, current_user.id, db) for m in memberships]


# ── Create ────────────────────────────────────────────────
@router.post("", response_model=schemas.RoomOut)
def create_room(
    body: schemas.RoomCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if db.query(models.Room).filter(models.Room.name == body.name).first():
        raise HTTPException(400, "Room name already taken")

    room = models.Room(
        name=body.name,
        description=body.description,
        is_public=body.is_public,
        owner_id=current_user.id,
    )
    db.add(room)
    db.flush()

    membership = models.RoomMember(room_id=room.id, user_id=current_user.id, is_admin=True)
    db.add(membership)
    db.commit()
    db.refresh(room)
    return _room_out(room, current_user.id, db)


# ── Get single room ───────────────────────────────────────
@router.get("/invites/mine", response_model=List[schemas.RoomOut])
def my_invites_early(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    invites = db.query(models.RoomInvite).filter(models.RoomInvite.invitee_id == current_user.id).all()
    return [_room_out(inv.room, current_user.id, db) for inv in invites]


@router.get("/{room_id}", response_model=schemas.RoomOut)
def get_room(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    room = db.query(models.Room).filter(models.Room.id == room_id).first()
    if not room:
        raise HTTPException(404, "Room not found")
    if not room.is_public and not _is_member(db, room_id, current_user.id):
        raise HTTPException(403, "Not a member of this private room")
    return _room_out(room, current_user.id, db)


# ── Join ──────────────────────────────────────────────────
@router.post("/{room_id}/join")
def join_room(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    room = db.query(models.Room).filter(models.Room.id == room_id).first()
    if not room:
        raise HTTPException(404, "Room not found")
    if not room.is_public:
        raise HTTPException(403, "Room is private – join via invite")
    if _is_banned(db, room_id, current_user.id):
        raise HTTPException(403, "You are banned from this room")
    if _is_member(db, room_id, current_user.id):
        raise HTTPException(400, "Already a member")

    # §3.1 — cap at 1000 members per room
    member_count = db.query(models.RoomMember).filter(models.RoomMember.room_id == room_id).count()
    if member_count >= 1000:
        raise HTTPException(400, "Room is full (max 1000 members)")

    db.add(models.RoomMember(room_id=room_id, user_id=current_user.id))
    db.commit()
    return {"detail": "Joined"}


# ── Leave ─────────────────────────────────────────────────
@router.post("/{room_id}/leave")
def leave_room(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    room = db.query(models.Room).filter(models.Room.id == room_id).first()
    if not room:
        raise HTTPException(404, "Room not found")
    if room.owner_id == current_user.id:
        raise HTTPException(400, "Owner cannot leave – delete the room instead")
    m = _is_member(db, room_id, current_user.id)
    if not m:
        raise HTTPException(400, "Not a member")
    db.delete(m)
    db.commit()
    return {"detail": "Left"}


# ── Delete room ───────────────────────────────────────────
@router.delete("/{room_id}")
def delete_room(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    import os
    room = db.query(models.Room).filter(models.Room.id == room_id).first()
    if not room:
        raise HTTPException(404, "Room not found")
    if room.owner_id != current_user.id:
        raise HTTPException(403, "Only the owner can delete a room")

    from config import UPLOAD_DIR
    for msg in room.messages:
        for att in msg.attachments:
            try:
                os.remove(os.path.join(UPLOAD_DIR, att.stored_name))
            except OSError:
                pass

    db.delete(room)
    db.commit()
    return {"detail": "Room deleted"}


# ── Members list ──────────────────────────────────────────
@router.get("/{room_id}/members", response_model=List[schemas.RoomMemberOut])
def get_members(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if not _is_member(db, room_id, current_user.id):
        raise HTTPException(403, "Not a member")
    members = db.query(models.RoomMember).filter(models.RoomMember.room_id == room_id).all()
    result = []
    for m in members:
        u = m.user
        result.append(schemas.RoomMemberOut(
            user_id=m.user_id,
            username=u.username,
            display_name=u.display_name or "",
            status_message=u.status_message or "",
            avatar_url=f"/api/files/avatar/{u.id}" if u.avatar_stored_name else None,
            is_admin=m.is_admin,
            status='offline',  # presence pushed via WS
        ))
    return result


# ── Kick / ban ────────────────────────────────────────────
@router.post("/{room_id}/ban/{user_id}")
def ban_member(
    room_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    room = db.query(models.Room).filter(models.Room.id == room_id).first()
    if not room:
        raise HTTPException(404, "Room not found")

    my_membership = _is_member(db, room_id, current_user.id)
    if not my_membership or not my_membership.is_admin:
        raise HTTPException(403, "Admin only")
    if user_id == room.owner_id:
        raise HTTPException(400, "Cannot ban the owner")

    # Remove membership
    m = _is_member(db, room_id, user_id)
    if m:
        db.delete(m)

    # Remove any pending invite (so they can be cleanly re-invited after unban)
    pending_invite = db.query(models.RoomInvite).filter(
        models.RoomInvite.room_id == room_id,
        models.RoomInvite.invitee_id == user_id,
    ).first()
    if pending_invite:
        db.delete(pending_invite)

    # Add ban
    if not _is_banned(db, room_id, user_id):
        db.add(models.RoomBan(room_id=room_id, user_id=user_id, banned_by=current_user.id))

    db.commit()
    return {"detail": "User banned"}


@router.delete("/{room_id}/ban/{user_id}")
def unban_member(
    room_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    my_membership = _is_member(db, room_id, current_user.id)
    if not my_membership or not my_membership.is_admin:
        raise HTTPException(403, "Admin only")

    ban = db.query(models.RoomBan).filter(
        models.RoomBan.room_id == room_id,
        models.RoomBan.user_id == user_id,
    ).first()
    if not ban:
        raise HTTPException(404, "Ban not found")
    db.delete(ban)
    db.commit()
    return {"detail": "Unbanned"}


@router.get("/{room_id}/bans", response_model=List[schemas.RoomBanOut])
def list_bans(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    my_membership = _is_member(db, room_id, current_user.id)
    if not my_membership or not my_membership.is_admin:
        raise HTTPException(403, "Admin only")

    bans = db.query(models.RoomBan).filter(models.RoomBan.room_id == room_id).all()
    return [
        schemas.RoomBanOut(
            id=b.id,
            user_id=b.user_id,
            username=b.user.username,
            banned_by=b.banned_by,
            banned_by_username=b.banner.username if b.banner else None,
            banned_at=b.banned_at,
        )
        for b in bans
    ]


# ── Admin management ──────────────────────────────────────
@router.post("/{room_id}/admin/{user_id}")
def promote_admin(
    room_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    room = db.query(models.Room).filter(models.Room.id == room_id).first()
    if not room or room.owner_id != current_user.id:
        raise HTTPException(403, "Owner only")
    m = _is_member(db, room_id, user_id)
    if not m:
        raise HTTPException(404, "Not a member")
    m.is_admin = True
    db.commit()
    return {"detail": "Promoted"}


@router.delete("/{room_id}/admin/{user_id}")
def demote_admin(
    room_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    room = db.query(models.Room).filter(models.Room.id == room_id).first()
    if not room:
        raise HTTPException(404)
    my_m = _is_member(db, room_id, current_user.id)
    if not my_m or not my_m.is_admin:
        raise HTTPException(403, "Admin only")
    if user_id == room.owner_id:
        raise HTTPException(400, "Cannot remove owner's admin")

    m = _is_member(db, room_id, user_id)
    if not m:
        raise HTTPException(404, "Not a member")
    m.is_admin = False
    db.commit()
    return {"detail": "Demoted"}


# ── Invites ───────────────────────────────────────────────
@router.post("/{room_id}/invite")
async def invite_user(
    room_id: int,
    body: schemas.InviteRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    room = db.query(models.Room).filter(models.Room.id == room_id).first()
    if not room:
        raise HTTPException(404, "Room not found")
    if not _is_member(db, room_id, current_user.id):
        raise HTTPException(403, "Must be a member to invite")

    invitee = db.query(models.User).filter(models.User.username == body.username).first()
    if not invitee:
        raise HTTPException(404, "User not found")
    if _is_member(db, room_id, invitee.id):
        raise HTTPException(400, "Already a member")
    if _is_banned(db, room_id, invitee.id):
        raise HTTPException(400, "User is banned from this room")

    existing = db.query(models.RoomInvite).filter(
        models.RoomInvite.room_id == room_id,
        models.RoomInvite.invitee_id == invitee.id,
    ).first()
    if existing:
        # Update inviter in case it changed, but always re-notify
        existing.inviter_id = current_user.id
    else:
        db.add(models.RoomInvite(
            room_id=room_id,
            inviter_id=current_user.id,
            invitee_id=invitee.id,
        ))
    db.commit()

    # Notify invitee in real-time via Redis -> WebSocket
    await publish(user_channel(invitee.id), {
        "type": "room_invite",
        "room": {
            "id": room.id,
            "name": room.name,
            "description": room.description,
            "is_public": room.is_public,
        },
        "inviter_username": current_user.username,
    })
    return {"detail": "Invited"}


# (duplicate /invites/mine removed)


@router.post("/{room_id}/invite/accept")
def accept_invite(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    invite = db.query(models.RoomInvite).filter(
        models.RoomInvite.room_id == room_id,
        models.RoomInvite.invitee_id == current_user.id,
    ).first()
    if not invite:
        raise HTTPException(404, "Invite not found")
    if _is_banned(db, room_id, current_user.id):
        raise HTTPException(403, "You are banned from this room")

    if not _is_member(db, room_id, current_user.id):
        db.add(models.RoomMember(room_id=room_id, user_id=current_user.id))

    db.delete(invite)
    db.commit()
    return {"detail": "Joined room"}


@router.post("/{room_id}/invite/decline")
def decline_invite(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    invite = db.query(models.RoomInvite).filter(
        models.RoomInvite.room_id == room_id,
        models.RoomInvite.invitee_id == current_user.id,
    ).first()
    if invite:
        db.delete(invite)
        db.commit()
    return {"detail": "Declined"}


# ── Mark as read ──────────────────────────────────────────
@router.post("/{room_id}/read")
def mark_read(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    uc = db.query(models.UnreadCount).filter(
        models.UnreadCount.user_id == current_user.id,
        models.UnreadCount.room_id == room_id,
    ).first()
    if uc:
        uc.count = 0
        db.commit()
    return {"detail": "Marked read"}
