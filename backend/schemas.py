from pydantic import BaseModel, EmailStr, field_validator
from datetime import datetime
from typing import Optional, List


# ── Auth ──────────────────────────────────────────────────
class RegisterRequest(BaseModel):
    email: str
    username: str
    password: str

    @field_validator("username")
    @classmethod
    def username_alnum(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3 or len(v) > 30:
            raise ValueError("Username must be 3-30 characters")
        if not all(c.isalnum() or c in "_-" for c in v):
            raise ValueError("Username may only contain letters, digits, _ and -")
        return v

    @field_validator("password")
    @classmethod
    def password_length(cls, v: str) -> str:
        if len(v) < 6:
            raise ValueError("Password must be at least 6 characters")
        return v


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class UpdateProfileRequest(BaseModel):
    display_name: Optional[str] = None
    bio: Optional[str] = None
    status_message: Optional[str] = None
    manual_status: Optional[str] = None  # online|away|busy|invisible|None

    @field_validator("display_name")
    @classmethod
    def dn_len(cls, v):
        if v is not None and len(v) > 100:
            raise ValueError("Display name too long")
        return v

    @field_validator("bio")
    @classmethod
    def bio_len(cls, v):
        if v is not None and len(v) > 300:
            raise ValueError("Bio too long (max 300)")
        return v

    @field_validator("status_message")
    @classmethod
    def sm_len(cls, v):
        if v is not None and len(v) > 150:
            raise ValueError("Status message too long (max 150)")
        return v

    @field_validator("manual_status")
    @classmethod
    def valid_manual(cls, v):
        if v is not None and v not in ("online", "away", "busy", "invisible", ""):
            raise ValueError("Invalid status")
        return v or None


class ResetPasswordRequest(BaseModel):
    username: str
    email: str          # Required alongside username to prevent account takeover
    new_password: str


# ── Users ─────────────────────────────────────────────────
class UserOut(BaseModel):
    id: int
    username: str
    email: str
    created_at: datetime
    status: Optional[str] = "offline"
    display_name: Optional[str] = ""
    bio: Optional[str] = ""
    status_message: Optional[str] = ""
    avatar_url: Optional[str] = None
    manual_status: Optional[str] = None

    class Config:
        from_attributes = True


class UserPublic(BaseModel):
    id: int
    username: str
    status: Optional[str] = "offline"
    display_name: Optional[str] = ""
    status_message: Optional[str] = ""
    avatar_url: Optional[str] = None

    class Config:
        from_attributes = True


class SessionOut(BaseModel):
    id: int
    ip_address: str
    user_agent: str
    created_at: datetime
    last_active: datetime
    is_current: bool = False

    class Config:
        from_attributes = True


# ── Rooms ─────────────────────────────────────────────────
class RoomCreate(BaseModel):
    name: str
    description: str = ""
    is_public: bool = True

    @field_validator("name")
    @classmethod
    def name_nonempty(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 100:
            raise ValueError("Room name must be 1-100 characters")
        return v


class RoomOut(BaseModel):
    id: int
    name: str
    description: str
    is_public: bool
    owner_id: Optional[int]
    created_at: datetime
    member_count: int = 0
    unread_count: int = 0
    is_admin: bool = False

    class Config:
        from_attributes = True


class RoomMemberOut(BaseModel):
    user_id: int
    username: str
    display_name: Optional[str] = ""
    status_message: Optional[str] = ""
    avatar_url: Optional[str] = None
    is_admin: bool
    status: str = "offline"

    class Config:
        from_attributes = True


class RoomBanOut(BaseModel):
    id: int
    user_id: int
    username: str
    banned_by: Optional[int]
    banned_by_username: Optional[str]
    banned_at: datetime

    class Config:
        from_attributes = True


class InviteRequest(BaseModel):
    username: str


# ── Messages ──────────────────────────────────────────────
class AttachmentOut(BaseModel):
    id: int
    original_name: str
    file_size: int
    mime_type: str
    comment: str

    class Config:
        from_attributes = True


class MessageOut(BaseModel):
    id: int
    content: str
    sender_id: Optional[int]
    sender_username: Optional[str]
    room_id: Optional[int]
    personal_chat_id: Optional[int]
    reply_to_id: Optional[int]
    reply_to_content: Optional[str] = None
    reply_to_sender: Optional[str] = None
    created_at: datetime
    edited_at: Optional[datetime]
    is_deleted: bool
    attachments: List[AttachmentOut] = []

    class Config:
        from_attributes = True


class SendMessageRequest(BaseModel):
    content: str = ""
    room_id: Optional[int] = None
    personal_chat_id: Optional[int] = None
    reply_to_id: Optional[int] = None

    @field_validator("content")
    @classmethod
    def content_size(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 3072:
            raise ValueError("Message text exceeds 3 KB")
        return v


class EditMessageRequest(BaseModel):
    content: str

    @field_validator("content")
    @classmethod
    def content_size(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 3072:
            raise ValueError("Message text exceeds 3 KB")
        return v


# ── Friends ───────────────────────────────────────────────
class FriendRequestCreate(BaseModel):
    username: str
    message: str = ""


class FriendRequestOut(BaseModel):
    id: int
    sender_id: int
    sender_username: str
    receiver_id: int
    message: str
    created_at: datetime
    status: str

    class Config:
        from_attributes = True


class PersonalChatOut(BaseModel):
    id: int
    other_user_id: int
    other_username: str
    other_status: str = "offline"
    unread_count: int = 0

    class Config:
        from_attributes = True
