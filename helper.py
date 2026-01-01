from fastapi import HTTPException
from config import MAX_FILE_SIZE, ALLOWED_EXTENSIONS
import os
import secrets
from datetime import datetime, timedelta


async def validate_file(file, content: bytes) -> None:
    """Validate uploaded file."""
    # Check extension
    file_ext = os.path.splitext(file.filename)[1].lower()
    if file_ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Extension {file_ext} not allowed")

    # Check size
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="File too large")

    if len(content) == 0:
        raise HTTPException(status_code=400, detail="File is empty")

    # Check MIME type
    allowed_mimes = {
        "image/jpeg",
        "image/png",
        "image/gif",
        "application/pdf",
        "text/plain",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    if file.content_type not in allowed_mimes:
        raise HTTPException(status_code=400, detail="Content type not allowed")


def generate_batch_token(user_id: int, batch_count: int) -> str:
    """
    Generate a strong, cryptographically secure batch token.
    Format: 8-character random URL-safe string (uppercase alphanumeric)
    Example: 'X7K9P2M4', 'B5N8Q1W6'

    This token is the ONLY security mechanism for file access, so it must be:
    - Cryptographically random (unpredictable)
    - Long enough to prevent brute force (8+ chars)
    - URL-safe (no special characters)
    """
    # Generate 12 random bytes and encode as URL-safe base64
    # This gives us ~16 characters, we'll take the first 8
    token = secrets.token_urlsafe(12)[:8].upper()
    # Replace URL-safe chars with alphanumeric only
    token = token.replace("-", "").replace("_", "")

    # Ensure we have at least 8 characters (rare edge case)
    while len(token) < 8:
        token += secrets.token_urlsafe(12)[:8].upper().replace("-", "").replace("_", "")

    return token[:8]


def calculate_expiry_date() -> datetime:
    """Calculate expiry date (current time + 5 days)."""
    return datetime.utcnow() + timedelta(days=5)


def is_expired(expires_at: datetime) -> bool:
    """Check if given expiry date has passed."""
    return datetime.utcnow() > expires_at
