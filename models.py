from sqlmodel import SQLModel, Field, Relationship
from typing import Optional
from datetime import datetime
from enum import Enum as PyEnum
from pydantic import EmailStr


class RoleEnum(str, PyEnum):
    """User roles for authorization."""

    ADMIN = "admin"
    USER = "user"


class File(SQLModel, table=True):
    """File storage model."""

    id: Optional[int] = Field(default=None, primary_key=True)
    original_name: str
    stored_name: str
    file_type: str
    file_size: int
    uploaded_at: datetime = Field(default_factory=datetime.utcnow)
    is_deleted: bool = Field(default=False, index=True)
    deleted_at: Optional[datetime] = None
    batch_id: int = Field(foreign_key="uploadbatch.id", index=True)
    # Foreign key to User
    user_id: int = Field(foreign_key="user.id", index=True)

    # Relationship back to User
    owner: Optional["User"] = Relationship(back_populates="files")
    upload_batch: Optional["UploadBatch"] = Relationship(back_populates="files")


class RefreshToken(SQLModel, table=True):
    """Store refresh tokens for token rotation."""

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    token: str = Field(unique=True, index=True)
    expires_at: datetime
    created_at: datetime = Field(default_factory=datetime.utcnow)
    is_revoked: bool = Field(default=False)

    # Relationship to User
    user: Optional["User"] = Relationship(back_populates="refresh_tokens")


class User(SQLModel, table=True):
    """User authentication model."""

    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True, min_length=3, max_length=50)
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    hashed_password: str
    role: RoleEnum = Field(default=RoleEnum.USER)
    is_active: bool = Field(default=True, index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    # Relationships
    upload_batches: list["UploadBatch"] = Relationship(back_populates="uploader")
    files: list[File] = Relationship(back_populates="owner", cascade_delete=True)
    refresh_tokens: list[RefreshToken] = Relationship(
        back_populates="user", cascade_delete=True
    )


class UploadBatch(SQLModel, table=True):
    """Group files uploaded together."""

    id: Optional[int] = Field(default=None, primary_key=True)
    batch_token: str = Field(unique=True, index=True)  # e.g., "A1", "A2", "A3"
    user_id: int = Field(foreign_key="user.id", index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    expires_at: datetime  # created_at + 5 days
    is_expired: bool = Field(default=False)

    # Relationships
    files: list["File"] = Relationship(back_populates="upload_batch")
    uploader: Optional["User"] = Relationship(back_populates="upload_batches")


class ExpiredFileLog(SQLModel, table=True):
    """Archive metadata for expired/deleted files."""

    id: Optional[int] = Field(default=None, primary_key=True)
    original_file_id: int  # Original file.id
    original_name: str
    stored_name: str
    file_type: str
    file_size: int
    uploaded_at: datetime
    expired_at: datetime = Field(default_factory=datetime.utcnow)
    expiry_reason: str  # "auto_expired" | "user_deleted" | "batch_expired"

    # Original upload info
    user_id: int
    batch_token: Optional[str]  # Associated batch token
    download_count: int = Field(default=0)  # Total downloads before expiry


class DownloadLog(SQLModel, table=True):
    """Track all file downloads."""

    id: Optional[int] = Field(default=None, primary_key=True)
    batch_token: str  # Which token was used
    file_id: int  # Which file was downloaded
    downloaded_by: int = Field(foreign_key="user.id")
    downloaded_at: datetime = Field(default_factory=datetime.utcnow)
    ip_address: Optional[str]  # Optional: track IP

    # Relationships
    downloader: Optional["User"] = Relationship()
