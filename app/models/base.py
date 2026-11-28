from sqlalchemy import DateTime
from sqlalchemy.orm import DeclarativeBase

Timestamp = DateTime(timezone=True)


class Base(DeclarativeBase):
    pass
