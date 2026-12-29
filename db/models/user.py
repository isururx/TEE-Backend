from datetime import datetime
from sqlalchemy import Column, Date, DateTime, Integer, String
from app.db.database import Base

USER_STATUS_ACTIVE = "active"
USER_STATUS_PENDING = "pending"
USER_STATUS_HOLD = "hold"
USER_STATUS_DEACTIVATED = "deactivated"
VALID_USER_STATUSES = (
    USER_STATUS_ACTIVE,
    USER_STATUS_PENDING,
    USER_STATUS_HOLD,
    USER_STATUS_DEACTIVATED,
)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    first_name = Column(String, nullable=True)
    last_name = Column(String, nullable=True)
    email = Column(String, unique=True, nullable=False, index=True)
    phone_num = Column(String)
    password = Column(String, nullable=False)
    role = Column(String, nullable=False)
    status = Column(String, default=USER_STATUS_ACTIVE, nullable=False)
    gender = Column(String, nullable=True)
    nic = Column(String, nullable=True)
    dob = Column(Date, nullable=True)
    address = Column(String, nullable=True)
    profile_image = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=True)
