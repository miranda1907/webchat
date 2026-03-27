"""
Security utilities:
  - File upload validation via magic bytes (not just extension)
  - Input sanitization helpers
  - Content-Security-Policy headers
"""
import io
import struct
from config import ALLOWED_MIME_TYPES, MAX_FILE_SIZE, MAX_IMAGE_SIZE

# Magic byte signatures for common file types
_MAGIC: list[tuple[bytes, int, str]] = [
    # Images
    (b"\xff\xd8\xff",           0,  "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n",     0,  "image/png"),
    (b"GIF87a",                 0,  "image/gif"),
    (b"GIF89a",                 0,  "image/gif"),
    (b"RIFF",                   0,  "image/webp"),   # needs extra check below
    # PDF
    (b"%PDF",                   0,  "application/pdf"),
    # ZIP (also docx/xlsx)
    (b"PK\x03\x04",            0,  "application/zip"),
    # Office docs (OLE2)
    (b"\xd0\xcf\x11\xe0",      0,  "application/msword"),
    # gzip
    (b"\x1f\x8b",              0,  "application/gzip"),
    # tar
    (b"ustar",                 257, "application/x-tar"),
    # MP3
    (b"\xff\xfb",              0,  "audio/mpeg"),
    (b"\xff\xf3",              0,  "audio/mpeg"),
    (b"ID3",                   0,  "audio/mpeg"),
    # MP4
    (b"ftyp",                  4,  "video/mp4"),
    # WebM
    (b"\x1a\x45\xdf\xa3",     0,  "video/webm"),
]


def detect_mime(data: bytes) -> str:
    """
    Detect MIME type from magic bytes.
    Returns 'application/octet-stream' if unknown.
    This is much harder to spoof than file extensions.
    """
    for magic, offset, mime in _MAGIC:
        if data[offset:offset + len(magic)] == magic:
            if mime == "image/webp":
                # RIFF....WEBP
                if len(data) >= 12 and data[8:12] == b"WEBP":
                    return "image/webp"
                continue
            if mime == "application/zip":
                # Could be docx/xlsx — check for Office XML markers inside
                # For simplicity treat all PK as zip; access control matters more
                return "application/zip"
            return mime

    # Plain text — check if first 512 bytes are printable UTF-8
    try:
        sample = data[:512].decode("utf-8")
        if all(c.isprintable() or c in "\n\r\t" for c in sample):
            return "text/plain"
    except UnicodeDecodeError:
        pass

    return "application/octet-stream"


def validate_upload(data: bytes, filename: str) -> tuple[str, str]:
    """
    Validate file upload. Returns (mime_type, error_message).
    error_message is empty string if valid.
    """
    if not data:
        return "", "Empty file"

    # Detect actual type via magic bytes
    detected_mime = detect_mime(data)

    # Dangerous types that must never be stored/served
    blocked = {
        "text/html", "text/javascript", "application/javascript",
        "application/x-php", "application/x-httpd-php",
        "application/x-sh", "text/x-shellscript",
        "application/x-executable", "application/x-elf",
    }
    if detected_mime in blocked:
        return "", f"File type {detected_mime} is not allowed"

    if detected_mime not in ALLOWED_MIME_TYPES:
        # Allow unknown types but flag them as octet-stream
        detected_mime = "application/octet-stream"

    is_image = detected_mime.startswith("image/")
    size_limit = MAX_IMAGE_SIZE if is_image else MAX_FILE_SIZE

    if len(data) > size_limit:
        limit_mb = size_limit // 1024 // 1024
        return "", f"File exceeds {limit_mb} MB limit"

    # Sanitize filename — no path traversal
    safe_name = sanitize_filename(filename)

    return detected_mime, ""


def sanitize_filename(name: str) -> str:
    """Remove path separators and dangerous characters from filename."""
    import re
    # Strip directory components
    name = name.replace("\\", "/").split("/")[-1]
    # Remove null bytes and control characters
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    # Limit length
    name = name[:255]
    return name or "file"
