"""
Bring the database schema up to date at start-up (docker-entrypoint.sh).

The Neon database was built before Alembic: it has the revision-0001 tables
but no alembic_version table, so a plain `alembic upgrade head` would try to
create `jobs` again and crash. On Oracle, deploy/restore.sh stamps it; on
Render the container meets that database directly, so this stamps it here.
"""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from app.config import DATABASE_URL

BACKEND = Path(__file__).resolve().parent.parent


def run(url: str = DATABASE_URL) -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))

    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    if "jobs" in tables and "alembic_version" not in tables:
        print("[migrate] database predates Alembic: stamping revision 0001")
        command.stamp(cfg, "0001")
    command.upgrade(cfg, "head")


if __name__ == "__main__":
    run()
