import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is not set")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()


def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()

def init_db():
    from app.db.models import (
        User,
        Disease,
        Treatment,
        PlantationBlock,
        DiseaseDetection,
        Worker,
        Attendance,
        Task,
        TaskWorker,
        HarvestRecord,
        BlockActivityLog,
        Supplier,
        InventoryItem,
        InventoryMovement,
        ActivityLog,
        RevokedToken,
    )
    Base.metadata.create_all(bind=engine)


def ensure_schema_updates():
    """Safely create new tables/columns on existing databases."""
    try:
        init_db()
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS profile_image VARCHAR"))
    except Exception:
        pass
