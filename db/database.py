import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base

load_dotenv()

UPLOADS_DIR = Path(os.getenv("UPLOADS_DIR", str(Path(__file__).resolve().parents[1] / "uploads")))
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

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
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS created_at TIMESTAMP"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS gender VARCHAR"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS nic VARCHAR"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS dob DATE"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS address VARCHAR"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS first_name VARCHAR"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS last_name VARCHAR"))
            conn.execute(text("ALTER TABLE workers ADD COLUMN IF NOT EXISTS gender VARCHAR"))
            conn.execute(text("ALTER TABLE workers ADD COLUMN IF NOT EXISTS first_name VARCHAR"))
            conn.execute(text("ALTER TABLE workers ADD COLUMN IF NOT EXISTS last_name VARCHAR"))
            has_is_active = conn.execute(
                text(
                    "SELECT data_type FROM information_schema.columns "
                    "WHERE table_name = 'users' AND column_name = 'is_active'"
                )
            ).first()
            has_status = conn.execute(
                text(
                    "SELECT data_type FROM information_schema.columns "
                    "WHERE table_name = 'users' AND column_name = 'status'"
                )
            ).first()

            if has_is_active and not has_status:
                if has_is_active[0] == "boolean":
                    conn.execute(
                        text(
                            "ALTER TABLE users ALTER COLUMN is_active DROP DEFAULT;"
                            "ALTER TABLE users ALTER COLUMN is_active TYPE VARCHAR "
                            "USING CASE WHEN is_active IS TRUE THEN 'active' ELSE 'pending' END;"
                        )
                    )
                conn.execute(text("ALTER TABLE users RENAME COLUMN is_active TO status"))
                has_status = ("character varying",)

            if has_status:
                conn.execute(
                    text(
                        "UPDATE users SET status = CASE "
                        "WHEN LOWER(TRIM(COALESCE(status::text, ''))) IN ('true', '1', 'active') THEN 'active' "
                        "WHEN LOWER(TRIM(COALESCE(status::text, ''))) = 'hold' THEN 'hold' "
                        "WHEN LOWER(TRIM(COALESCE(status::text, ''))) IN ('deactivated', 'deactivate') THEN 'deactivated' "
                        "ELSE 'pending' END"
                    )
                )
                conn.execute(text("ALTER TABLE users ALTER COLUMN status SET DEFAULT 'active'"))
                conn.execute(text("ALTER TABLE users ALTER COLUMN status SET NOT NULL"))
    except Exception:
        pass

