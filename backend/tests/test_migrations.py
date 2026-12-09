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
        # No source and no posting date: marked "old" and hidden (CHANGES.md step 19).
        assert conn.exec_driver_sql("SELECT source FROM jobs").scalar_one() == "old"


def test_start_up_migration_adopts_a_database_from_before_alembic(tmp_path):
    """On Render the container starts against the old Neon database directly (no restore.sh to stamp it)."""
    from sqlalchemy import text

    from app import migrate

    cfg, url = _upgrade(tmp_path)
    command.downgrade(cfg, "0001")
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE alembic_version"))  # the Neon-era database: tables, no Alembic

    migrate.run(url)
    insp = inspect(create_engine(url))
    assert set(insp.get_table_names()) - {"alembic_version"} == set(Base.metadata.tables)
    migrate.run(url)  # the next start is a no-op


def test_start_up_migration_builds_an_empty_database(tmp_path):
    from app import migrate

    url = f"sqlite:///{(tmp_path / 'new.db').as_posix()}"
    migrate.run(url)
    assert set(inspect(create_engine(url)).get_table_names()) - {"alembic_version"} == set(Base.metadata.tables)


def test_deleting_a_job_keeps_its_tailored_cvs(tmp_path):
    cfg, url = _upgrade(tmp_path)
    fks = inspect(create_engine(url)).get_foreign_keys("cv_documents")
    job_fk = next(fk for fk in fks if fk["referred_table"] == "jobs")
    assert job_fk["options"].get("ondelete") == "SET NULL"
