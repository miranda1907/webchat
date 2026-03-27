import os
import secrets

SECRET_KEY: str = os.getenv("SECRET_KEY", "")
if not SECRET_KEY or SECRET_KEY == "CHANGE_THIS_TO_A_RANDOM_64_CHAR_STRING":
    import sys
    if "pytest" not in sys.modules:
        # Generate a random key at startup if not set (development only)
        SECRET_KEY = secrets.token_hex(32)
        print("WARNING: SECRET_KEY not set. Using a random key — sessions will reset on restart.")

ALGORITHM: str = "HS256"
DATABASE_URL: str = os.getenv("DATABASE_URL", "")
if not DATABASE_URL:
    DATABASE_URL = "postgresql+psycopg2://webchat:changeme_in_production@localhost:5432/webchat"
    print("WARNING: DATABASE_URL not set. Defaulting to local PostgreSQL — set this env var!")
REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# CORS — restrict to your actual domain in production
ALLOWED_ORIGINS: list[str] = [
    o.strip() for o in os.getenv("ALLOWED_ORIGINS", "http://localhost").split(",") if o.strip()
]

UPLOAD_DIR: str = "./uploads"
MAX_FILE_SIZE: int = 20 * 1024 * 1024   # 20 MB
MAX_IMAGE_SIZE: int = 3 * 1024 * 1024   # 3 MB

# Allowed MIME types for uploads — verified via magic bytes, not just extension
ALLOWED_MIME_TYPES: set[str] = {
    # Images
    "image/jpeg", "image/png", "image/gif", "image/webp",
    # Documents
    "application/pdf", "text/plain",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    # Archives
    "application/zip", "application/x-tar", "application/gzip",
    # Audio/video
    "audio/mpeg", "audio/ogg", "video/mp4", "video/webm",
}

AFK_SECONDS: int = 60
PRESENCE_TTL: int = 3700

# Rate limiting
RATE_LIMIT_LOGIN: str = "10/minute"
RATE_LIMIT_REGISTER: str = "5/minute"
RATE_LIMIT_MESSAGES: str = "60/minute"
RATE_LIMIT_RESET: str = "3/minute"  # §2.1.4 — prevent brute-force account takeover
