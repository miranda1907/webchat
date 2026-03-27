from datetime import datetime, timezone
from typing import Optional
import secrets

from jose import JWTError, jwt
from passlib.context import CryptContext

from config import SECRET_KEY, ALGORITHM

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_access_token(user_id: int) -> str:
    """Create a JWT that encodes user_id.
    No expiry in the token itself — the Session row in the DB is the revocation
    mechanism (spec §3.5: no automatic logout due to inactivity).
    Sessions are invalidated by explicit logout or the revoke-session endpoint.
    """
    return jwt.encode(
        {"sub": str(user_id)},
        SECRET_KEY,
        algorithm=ALGORITHM,
    )


def decode_token(token: str) -> Optional[int]:
    """Return user_id from token, or None if invalid/expired."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        return None


def generate_session_token() -> str:
    return secrets.token_urlsafe(48)
