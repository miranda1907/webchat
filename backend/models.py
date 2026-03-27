from sqlalchemy import (
    Column, Index, Integer, String, Text, Boolean, DateTime, ForeignKey, UniqueConstraint
)
from sqlalchemy.orm import relationship
from datetime import datetime, timezone

_now = lambda: datetime.now(timezone.utc)

from database import Base


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    username = Column(String(50), unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)
    is_active = Column(Boolean, default=True)
    # Profile fields
    display_name = Column(String(100), default="")
    bio = Column(String(300), default="")
    avatar_stored_name = Column(String, nullable=True)   # UUID filename on disk
    # Manual status: online|away|busy|invisible  (None = auto-detected)
    manual_status = Column(String(16), nullable=True)
    status_message = Column(String(150), default="")

    sessions = relationship("Session", back_populates="user", cascade="all, delete-orphan")
    owned_rooms = relationship("Room", foreign_keys="Room.owner_id", back_populates="owner")
    room_memberships = relationship("RoomMember", back_populates="user", cascade="all, delete-orphan")
    sent_messages = relationship("Message", foreign_keys="Message.sender_id", back_populates="sender")


class Session(Base):
    __tablename__ = "sessions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token = Column(String, unique=True, index=True, nullable=False)
    ip_address = Column(String(64), default="")
    user_agent = Column(String(512), default="")
    created_at = Column(DateTime(timezone=True), default=_now)
    last_active = Column(DateTime(timezone=True), default=_now)

    user = relationship("User", back_populates="sessions")


class Room(Base):
    __tablename__ = "rooms"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, index=True, nullable=False)
    description = Column(Text, default="")
    is_public = Column(Boolean, default=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)

    owner = relationship("User", foreign_keys=[owner_id], back_populates="owned_rooms")
    members = relationship("RoomMember", back_populates="room", cascade="all, delete-orphan")
    bans = relationship("RoomBan", back_populates="room", cascade="all, delete-orphan")
    messages = relationship("Message", back_populates="room", cascade="all, delete-orphan")
    invites = relationship("RoomInvite", back_populates="room", cascade="all, delete-orphan")


class RoomMember(Base):
    __tablename__ = "room_members"
    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    is_admin = Column(Boolean, default=False)
    joined_at = Column(DateTime(timezone=True), default=_now)

    room = relationship("Room", back_populates="members")
    user = relationship("User", back_populates="room_memberships")

    __table_args__ = (UniqueConstraint("room_id", "user_id"),)


class RoomBan(Base):
    __tablename__ = "room_bans"
    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    banned_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    banned_at = Column(DateTime(timezone=True), default=_now)

    room = relationship("Room", back_populates="bans")
    user = relationship("User", foreign_keys=[user_id])
    banner = relationship("User", foreign_keys=[banned_by])

    __table_args__ = (UniqueConstraint("room_id", "user_id"),)


class RoomInvite(Base):
    __tablename__ = "room_invites"
    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    inviter_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    invitee_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)

    room = relationship("Room", back_populates="invites")
    inviter = relationship("User", foreign_keys=[inviter_id])
    invitee = relationship("User", foreign_keys=[invitee_id])

    __table_args__ = (UniqueConstraint("room_id", "invitee_id"),)


class PersonalChat(Base):
    __tablename__ = "personal_chats"
    id = Column(Integer, primary_key=True)
    user1_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    user2_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)

    user1 = relationship("User", foreign_keys=[user1_id])
    user2 = relationship("User", foreign_keys=[user2_id])
    messages = relationship("Message", back_populates="personal_chat", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("user1_id", "user2_id"),)


class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True)
    content = Column(Text, default="")
    sender_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=True)
    personal_chat_id = Column(Integer, ForeignKey("personal_chats.id", ondelete="CASCADE"), nullable=True)
    reply_to_id = Column(Integer, ForeignKey("messages.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    is_deleted = Column(Boolean, default=False)

    sender = relationship("User", foreign_keys=[sender_id], back_populates="sent_messages")
    room = relationship("Room", back_populates="messages")
    personal_chat = relationship("PersonalChat", back_populates="messages")
    reply_to = relationship("Message", remote_side="Message.id", foreign_keys=[reply_to_id])
    attachments = relationship("Attachment", back_populates="message", cascade="all, delete-orphan")

    # Composite indexes for fast paginated history queries (§3.2 — support 10k+ messages)
    __table_args__ = (
        Index("ix_messages_room_id_id", "room_id", "id"),
        Index("ix_messages_pc_id_id", "personal_chat_id", "id"),
    )


class Attachment(Base):
    __tablename__ = "attachments"
    id = Column(Integer, primary_key=True)
    message_id = Column(Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False)
    stored_name = Column(String, nullable=False)   # UUID filename on disk
    original_name = Column(String, nullable=False)  # original filename
    file_size = Column(Integer, default=0)
    mime_type = Column(String(128), default="application/octet-stream")
    comment = Column(String(256), default="")
    uploaded_at = Column(DateTime(timezone=True), default=_now)

    message = relationship("Message", back_populates="attachments")


class Friendship(Base):
    __tablename__ = "friendships"
    id = Column(Integer, primary_key=True)
    user1_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    user2_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)

    user1 = relationship("User", foreign_keys=[user1_id])
    user2 = relationship("User", foreign_keys=[user2_id])

    __table_args__ = (UniqueConstraint("user1_id", "user2_id"),)


class FriendRequest(Base):
    __tablename__ = "friend_requests"
    id = Column(Integer, primary_key=True)
    sender_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    receiver_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    message = Column(String(256), default="")
    created_at = Column(DateTime(timezone=True), default=_now)
    status = Column(String(16), default="pending")   # pending | accepted | rejected

    sender = relationship("User", foreign_keys=[sender_id])
    receiver = relationship("User", foreign_keys=[receiver_id])

    __table_args__ = (UniqueConstraint("sender_id", "receiver_id"),)


class UserBan(Base):
    __tablename__ = "user_bans"
    id = Column(Integer, primary_key=True)
    banner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    banned_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)

    banner = relationship("User", foreign_keys=[banner_id])
    banned = relationship("User", foreign_keys=[banned_id])

    __table_args__ = (UniqueConstraint("banner_id", "banned_id"),)


class UnreadCount(Base):
    __tablename__ = "unread_counts"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=True)
    personal_chat_id = Column(Integer, ForeignKey("personal_chats.id", ondelete="CASCADE"), nullable=True)
    count = Column(Integer, default=0)

    __table_args__ = (UniqueConstraint("user_id", "room_id"), UniqueConstraint("user_id", "personal_chat_id"))
