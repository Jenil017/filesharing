from typing import cast
from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select, func
from loguru import logger
from datetime import datetime

from database import get_session
from models import User, RoleEnum
from routers.auth import get_admin_user, UserResponse

admin_router = APIRouter(prefix="/admin", tags=["admin"])


@admin_router.get("/users", response_model=dict)
def list_users(
    skip: int = 0,
    limit: int = 50,
    session: Session = Depends(get_session),
    current_admin: User = Depends(get_admin_user),
):
    """List all users - admin only."""
    total = session.exec(select(func.count()).select_from(User)).one() or 0
    users = session.exec(select(User).offset(skip).limit(limit)).all()

    logger.info(f"Admin {current_admin.username} listed users")

    return {
        "total": total,
        "count": len(users),
        "users": [
            UserResponse(
                id=cast(int, u.id),
                username=u.username,
                email=u.email,
                role=u.role,
                is_active=u.is_active,
                created_at=u.created_at,
            ).model_dump()
            for u in users
        ],
    }


@admin_router.get("/users/{user_id}", response_model=UserResponse)
def get_user(
    user_id: int,
    session: Session = Depends(get_session),
    current_admin: User = Depends(get_admin_user),
):
    """Get specific user details - admin only."""
    user = session.get(User, user_id)

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    logger.info(f"Admin {current_admin.username} viewed user {user.username}")

    return UserResponse(
        id=cast(int, user.id),
        username=user.username,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@admin_router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    updates: dict,
    session: Session = Depends(get_session),
    current_admin: User = Depends(get_admin_user),
):
    """Update user - admin only. Can update: email, role, is_active."""
    user = session.get(User, user_id)

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Don't allow admin to deactivate themselves
    if user_id == current_admin.id and updates.get("is_active") is False:
        raise HTTPException(
            status_code=400, detail="Cannot deactivate your own account"
        )

    # Allow updates to specific fields only
    allowed_fields = {"email", "role", "is_active"}

    for field, value in updates.items():
        if field not in allowed_fields:
            raise HTTPException(
                status_code=400, detail=f"Field '{field}' cannot be updated"
            )

        if field == "email":
            # Check if email already exists
            existing = session.exec(
                select(User).where(User.email == value, User.id != user_id)
            ).first()
            if existing:
                raise HTTPException(status_code=400, detail="Email already in use")
            user.email = value

        elif field == "role":
            if value not in [r.value for r in RoleEnum]:
                raise HTTPException(status_code=400, detail="Invalid role")
            user.role = RoleEnum(value)

        elif field == "is_active":
            user.is_active = bool(value)

    user.updated_at = datetime.utcnow()
    session.add(user)
    session.commit()
    session.refresh(user)

    logger.info(
        f"Admin {current_admin.username} updated user {user.username}: {updates}"
    )

    return UserResponse(
        id=cast(int, user.id),
        username=user.username,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@admin_router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    session: Session = Depends(get_session),
    current_admin: User = Depends(get_admin_user),
):
    """Delete user - admin only."""
    if user_id == current_admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete your own account")

    user = session.get(User, user_id)

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    username = user.username

    try:
        session.delete(user)
        session.commit()
        logger.info(f"Admin {current_admin.username} deleted user {username}")
        return {"message": f"User {username} deleted successfully"}
    except Exception as e:
        session.rollback()
        logger.error(f"Failed to delete user: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete user")
