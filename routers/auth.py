from datetime import datetime, timedelta
from typing import Optional, cast
from fastapi import APIRouter, Depends, HTTPException, status, Response, Request
from fastapi.security import HTTPBearer
from sqlmodel import Session, select
from pydantic import BaseModel, EmailStr
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from loguru import logger
import uuid

from database import get_session
from models import User, RoleEnum, RefreshToken
from config import (
    SECRET_KEY,
    ALGORITHM,
    ACCESS_TOKEN_EXPIRE_MINUTES,
    REFRESH_TOKEN_EXPIRE_DAYS,
    COOKIE_SECURE,
    COOKIE_HTTPONLY,
    COOKIE_SAMESITE,
    COOKIE_DOMAIN,
)

# Password hashing
ph = PasswordHasher()
security = HTTPBearer()


# -------- Password Functions --------
def hash_password(password: str) -> str:
    """Hash password using Argon2."""
    return ph.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password using Argon2."""
    try:
        ph.verify(hashed_password, plain_password)
        return True
    except VerifyMismatchError:
        return False


# -------- JWT Token Functions --------
def create_access_token(user_id: int) -> str:
    """Create access token (short-lived)."""
    to_encode = {
        "sub": str(user_id),
        "type": "access",
        "exp": datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def create_refresh_token(user_id: int) -> str:
    """Create refresh token (long-lived)."""
    token_id = str(uuid.uuid4())
    to_encode = {
        "sub": str(user_id),
        "type": "refresh",
        "token_id": token_id,
        "exp": datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
    }
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def verify_access_token(token: str) -> dict:
    """Verify access token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])

        if payload.get("type") != "access":
            raise HTTPException(status_code=401, detail="Invalid token type")

        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")

        return {"user_id": int(user_id)}

    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


def verify_refresh_token(token: str) -> dict:
    """Verify refresh token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])

        if payload.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid token type")

        user_id = payload.get("sub")
        token_id = payload.get("token_id")

        if not user_id or not token_id:
            raise HTTPException(status_code=401, detail="Invalid token")

        return {"user_id": int(user_id), "token_id": token_id}

    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Refresh token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


# -------- Cookie Helper Functions --------
def set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    """Set HTTP-only cookies for access and refresh tokens."""
    # Set access token cookie
    response.set_cookie(
        key="access_token",
        value=access_token,
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        httponly=COOKIE_HTTPONLY,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        domain=COOKIE_DOMAIN,
    )

    # Set refresh token cookie
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        httponly=COOKIE_HTTPONLY,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        domain=COOKIE_DOMAIN,
    )
    logger.debug("Auth cookies set successfully")


def clear_auth_cookies(response: Response) -> None:
    """Clear authentication cookies on logout."""
    response.delete_cookie(key="access_token", domain=COOKIE_DOMAIN)
    response.delete_cookie(key="refresh_token", domain=COOKIE_DOMAIN)
    logger.debug("Auth cookies cleared")


def get_token_from_cookie_or_header(
    request: Request, credentials=Depends(HTTPBearer(auto_error=False))
) -> str:
    """Get token from cookie (preferred) or Authorization header (fallback)."""
    # Try to get from cookie first
    token = request.cookies.get("access_token")
    if token:
        logger.debug("Token retrieved from cookie")
        return token

    # Fallback to Authorization header for backward compatibility
    if credentials:
        logger.debug("Token retrieved from Authorization header")
        return credentials.credentials

    raise HTTPException(
        status_code=401,
        detail="Not authenticated. Please provide token via cookie or Authorization header",
    )


# -------- Dependency Functions --------
def get_current_user(
    request: Request,
    session: Session = Depends(get_session),
    token: str = Depends(get_token_from_cookie_or_header),
) -> User:
    """Get current authenticated user from access token (cookie or header)."""
    token_data = verify_access_token(token)
    user_id = token_data["user_id"]

    user = session.exec(select(User).where(User.id == user_id)).first()

    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    if not user.is_active:
        raise HTTPException(status_code=403, detail="User account inactive")

    return user


def get_admin_user(current_user: User = Depends(get_current_user)) -> User:
    """Get current user and verify admin role."""
    if current_user.role != RoleEnum.ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required")

    return current_user


# -------- Pydantic Schemas --------
class TokenPair(BaseModel):
    """Token pair response."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user_id: int
    username: str
    role: RoleEnum


class AccessTokenResponse(BaseModel):
    """Single access token response."""

    access_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    """Login request."""

    username: str
    password: str


class RegisterRequest(BaseModel):
    """Registration request with validation."""

    username: str
    email: EmailStr  # Validates email format
    password: str

    @staticmethod
    def validate_password(password: str) -> str:
        """Validate password strength."""
        if len(password) < 8:
            raise ValueError("Password must be at least 8 characters long")

        if not any(char.isupper() for char in password):
            raise ValueError("Password must contain at least one uppercase letter")

        if not any(char in "!@#$%^&*()_+-=[]{}|;:,.<>?/~`" for char in password):
            raise ValueError(
                "Password must contain at least one special character (!@#$%^&* etc.)"
            )

        return password

    @staticmethod
    def validate_username(username: str) -> str:
        """Validate username."""
        if len(username) < 3:
            raise ValueError("Username must be at least 3 characters long")

        if len(username) > 50:
            raise ValueError("Username must not exceed 50 characters")

        if not username.isalnum() and not all(
            c.isalnum() or c in "_-" for c in username
        ):
            raise ValueError(
                "Username can only contain letters, numbers, hyphens, and underscores"
            )

        return username

    def model_post_init(self, __context) -> None:
        """Run validators after model initialization."""
        self.username = self.validate_username(self.username)
        self.password = self.validate_password(self.password)


class UserResponse(BaseModel):
    """User info response."""

    id: int
    username: str
    email: str
    role: RoleEnum
    is_active: bool
    created_at: datetime


# -------- Auth Routes --------
router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserResponse)
def register(request: RegisterRequest, session: Session = Depends(get_session)):
    """Register new user."""
    # Check username exists
    if session.exec(select(User).where(User.username == request.username)).first():
        raise HTTPException(status_code=400, detail="Username already taken")

    # Check email exists
    if session.exec(select(User).where(User.email == request.email)).first():
        raise HTTPException(status_code=400, detail="Email already registered")

    # Create user
    user = User(
        username=request.username,
        email=request.email,
        hashed_password=hash_password(request.password),
        role=RoleEnum.USER,
    )

    session.add(user)
    session.commit()
    session.refresh(user)

    logger.info(f"User registered: {user.username}")

    return UserResponse(
        id=cast(int, user.id),
        username=user.username,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.post("/login", response_model=TokenPair)
def login(
    request: LoginRequest, response: Response, session: Session = Depends(get_session)
):
    """Login user and return token pair. Tokens also set as HTTP-only cookies."""
    user = session.exec(select(User).where(User.username == request.username)).first()

    if not user or not verify_password(request.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    if not user.is_active:
        raise HTTPException(status_code=403, detail="User account inactive")

    # Create tokens
    access_token = create_access_token(cast(int, user.id))
    refresh_token = create_refresh_token(cast(int, user.id))

    # Store refresh token in DB for rotation
    payload = jwt.decode(refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
    token_record = RefreshToken(
        user_id=cast(int, user.id),
        token=refresh_token,
        expires_at=datetime.fromtimestamp(payload["exp"]),
        is_revoked=False,
    )
    session.add(token_record)
    session.commit()

    # Set tokens as HTTP-only cookies
    set_auth_cookies(response, access_token, refresh_token)

    logger.info(f"User logged in: {user.username}")

    return TokenPair(
        access_token=access_token,
        refresh_token=refresh_token,
        user_id=cast(int, user.id),
        username=user.username,
        role=user.role,
    )


@router.post("/refresh", response_model=TokenPair)
def refresh_access_token(
    http_request: Request,
    response: Response,
    session: Session = Depends(get_session),
    request_body: dict = None,
):
    """
    Refresh access token using refresh token from cookie or request body.
    Implements token rotation: old refresh token revoked, new one issued.
    """
    # Try to get refresh token from cookie first, then from request body
    refresh_token = http_request.cookies.get("refresh_token")
    if not refresh_token and request_body:
        refresh_token = request_body.get("refresh_token")

    if not refresh_token:
        raise HTTPException(
            status_code=400,
            detail="Refresh token required (provide via cookie or request body)",
        )

    # Verify refresh token
    token_data = verify_refresh_token(refresh_token)
    user_id = token_data["user_id"]
    token_id = token_data["token_id"]

    # Check token in DB
    token_record = session.exec(
        select(RefreshToken).where(
            (RefreshToken.user_id == user_id) & (RefreshToken.token == refresh_token)
        )
    ).first()

    if not token_record or token_record.is_revoked:
        raise HTTPException(status_code=401, detail="Invalid or revoked token")

    # Get user
    user = session.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or inactive")

    # Create new tokens (token rotation)
    new_access_token = create_access_token(cast(int, user.id))
    new_refresh_token = create_refresh_token(cast(int, user.id))

    # Revoke old refresh token
    token_record.is_revoked = True

    # Store new refresh token
    payload = jwt.decode(new_refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
    new_token_record = RefreshToken(
        user_id=cast(int, user.id),
        token=new_refresh_token,
        expires_at=datetime.fromtimestamp(payload["exp"]),
        is_revoked=False,
    )
    session.add(new_token_record)
    session.commit()

    # Set new tokens as HTTP-only cookies
    set_auth_cookies(response, new_access_token, new_refresh_token)

    logger.info(f"Token refreshed for user: {user.username}")

    return TokenPair(
        access_token=new_access_token,
        refresh_token=new_refresh_token,
        user_id=cast(int, user.id),
        username=user.username,
        role=user.role,
    )


@router.post("/logout")
def logout(
    http_request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    request_body: dict = None,
):
    """Logout: revoke refresh token and clear cookies."""
    # Try to get refresh token from cookie first, then from request body
    refresh_token = http_request.cookies.get("refresh_token")
    if not refresh_token and request_body:
        refresh_token = request_body.get("refresh_token")

    if refresh_token:
        try:
            payload = jwt.decode(refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
            token_id = payload.get("token_id")

            token_record = session.exec(
                select(RefreshToken).where(
                    (RefreshToken.user_id == current_user.id)
                    & (RefreshToken.token == refresh_token)
                )
            ).first()

            if token_record:
                token_record.is_revoked = True
                session.commit()
        except:
            pass

    # Clear authentication cookies
    clear_auth_cookies(response)

    logger.info(f"User logged out: {current_user.username}")

    return {"message": "Logged out successfully"}


@router.get("/me", response_model=UserResponse)
def get_current_user_info(current_user: User = Depends(get_current_user)):
    """Get current user info."""
    return UserResponse(
        id=cast(int, current_user.id),
        username=current_user.username,
        email=current_user.email,
        role=current_user.role,
        is_active=current_user.is_active,
        created_at=current_user.created_at,
    )
