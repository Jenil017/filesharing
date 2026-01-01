"""
Script to create an initial admin user.
Run this once to set up the first admin account.
"""

from sqlmodel import Session, select
from database import engine, init_db
from models import User, RoleEnum
from routers.auth import hash_password


def create_admin():
    """Create initial admin user if not exists."""
    # Initialize database
    init_db()

    # Admin credentials
    admin_username = "admin"
    admin_email = "admin@example.com"
    admin_password = "admin123"  # CHANGE THIS IN PRODUCTION!

    with Session(engine) as session:
        # Check if admin already exists
        existing_admin = session.exec(
            select(User).where(User.username == admin_username)
        ).first()

        if existing_admin:
            print(f"❌ Admin user '{admin_username}' already exists")
            return

        # Create admin user
        admin = User(
            username=admin_username,
            email=admin_email,
            hashed_password=hash_password(admin_password),
            role=RoleEnum.ADMIN,
            is_active=True,
        )

        session.add(admin)
        session.commit()
        session.refresh(admin)

        print(f"✅ Admin user created successfully!")
        print(f"   Username: {admin_username}")
        print(f"   Email: {admin_email}")
        print(f"   Password: {admin_password}")
        print(f"\n⚠️  IMPORTANT: Change the admin password after first login!")


if __name__ == "__main__":
    create_admin()
