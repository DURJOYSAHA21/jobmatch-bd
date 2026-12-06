"""Production builds its schema with Alembic: the migrations must produce exactly the models' tables."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from app.database import Base

BACKEND = Path(__file__).resolve().parent.parent


def _upgrade(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    return cfg, url


def test_migrations_match_models(tmp_path):
    _, url = _upgrade(tmp_path)
    insp = inspect(create_engine(url))
    assert set(insp.get_table_names()) - {"alembic_version"} == set(Base.metadata.tables)
    for table in Base.metadata.sorted_tables:
        cols = {c["name"] for c in insp.get_columns(table.name)}
        assert cols == {c.name for c in table.columns}, table.name


def test_upgrade_twice_is_a_no_op(tmp_path):
    cfg, _ = _upgrade(tmp_path)
    command.upgrade(cfg, "head")


def test_database_from_before_alembic_upgrades(tmp_path):
    """The Neon database was built without Alembic: restore it, stamp 0001, upgrade (DEPLOY.md)."""
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "0001")  # same tables as the pre-Alembic schema
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO jobs (title, company, description, location, source_url, created_at) "
            "VALUES ('Dev', 'Acme', 'Python', 'Dhaka', '', '2026-11-01')"
        )
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT source FROM jobs").scalar_one() == ""
