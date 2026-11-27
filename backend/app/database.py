from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import DATABASE_URL

# check_same_thread is only needed for SQLite (local dev); Postgres
# ignores unknown connect_args-equivalents so this stays a one-liner.
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

# Neon closes connections that sit idle, so test each pooled connection
# before use (pre_ping) and replace any older than 5 minutes (recycle).
engine = create_engine(
    DATABASE_URL, connect_args=connect_args, pool_pre_ping=True, pool_recycle=300
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
