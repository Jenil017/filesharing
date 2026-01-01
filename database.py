from sqlmodel import create_engine, Session, SQLModel
from config import DATABASE_URL

# Create engine
connect_args = {"check_same_thread": False} if "sqlite" in DATABASE_URL else {}
engine = create_engine(DATABASE_URL, echo=False, connect_args=connect_args)


def init_db() -> None:
    """Initialize database tables."""
    SQLModel.metadata.create_all(engine)
    print("✓ Database initialized")


def get_session():
    """FastAPI dependency for database session."""
    with Session(engine) as session:
        yield session