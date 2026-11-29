from sqlalchemy import Column, Integer, String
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
    email = Column(String, unique=True, nullable=False, index=True)
    phone_num = Column(String)
    password = Column(String, nullable=False)
    role = Column(String, nullable=False)
    status = Column(String, default=USER_STATUS_ACTIVE, nullable=False)
    profile_image = Column(String, nullable=True)