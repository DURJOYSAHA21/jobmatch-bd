import logging
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from app.config import CORS_ORIGIN_REGEX, CORS_ORIGINS, CORS_ORIGINS_RAW
from app.compliance import purge_scraped_jobs
from app.database import Base, SessionLocal, engine
from app.routers import auth, insights, jobs, match, profile, shortlist

logger = logging.getLogger("jobmatch")

app = FastAPI(
    title="JobMatch BD API",
    description="NLP-powered job discovery & matching for Bangladeshi job seekers.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(jobs.router)
app.include_router(match.router)
app.include_router(shortlist.router)
app.include_router(insights.router)


def _ensure_schema():
    """create_all won't add new columns to existing tables — patch those here."""
    Base.metadata.create_all(bind=engine)
    tables = set(inspect(engine).get_table_names())

    _add_missing_columns(
        "profiles",
        tables,
        {
            "email": "VARCHAR(255) DEFAULT ''",
            "access_token_hash": "VARCHAR(64)",
            "google_sub": "VARCHAR(255)",
            "google_email": "VARCHAR(255) DEFAULT ''",
            "job_filters": "TEXT DEFAULT ''",
        },
    )
    _add_missing_columns(
        "jobs",
        tables,
        {
            # NULL = no known deadline: old rows stay visible.
            "deadline": "DATE",
            "last_seen_at": "TIMESTAMP",
            # NULL = not encoded yet; the next fetch fills it in.
            "embedding": "BYTEA" if engine.dialect.name == "postgresql" else "BLOB",
            "embedding_key": "VARCHAR(32)",
            "source": "VARCHAR(40) DEFAULT ''",
        },
    )
    _add_missing_columns(
        "shortlist",
        tables,
        {
            "applied_at": "TIMESTAMP",
            "notes": "TEXT DEFAULT ''",
            "next_step": "VARCHAR(200) DEFAULT ''",
            "next_step_date": "DATE",
            "reminded_on": "DATE",
        },
    )
    if "profiles" in tables:
        # ADD COLUMN can't carry UNIQUE on SQLite, so enforce it with an index.
        # IF NOT EXISTS works on both SQLite and Postgres.
        with engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ix_profiles_google_sub "
                    "ON profiles (google_sub)"
                )
            )


def _add_missing_columns(table: str, tables: set[str], columns: dict[str, str]) -> None:
    if table not in tables:
        return
    existing = {col["name"] for col in inspect(engine).get_columns(table)}
    for name, ddl in columns.items():
        if name not in existing:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def _preload_model():
    """
    Load the embedding model in the background once the server is up.

    Without this, the first person to open the Matches tab pays for importing
    the embedding runtime AND loading the (80MB) model. Running it here — in a
    thread, so it never delays opening the port — means that cost is usually
    already paid by the time somebody clicks.
    """
    try:
        from app.nlp import embeddings

        embeddings.preload()
        logger.info("Embedding model preloaded and ready")
    except Exception:
        logger.warning("Model preload failed; will retry on first request")


@app.on_event("startup")
def on_startup():
    # Log the effective config: a wrong allowed-origin list is the most common
    # cause of "the frontend can't save anything", and the browser only reports
    # it as an opaque "Failed to fetch".
    print(f"[cors] raw            : {CORS_ORIGINS_RAW}")
    print(f"[cors] allowed origins: {CORS_ORIGINS}")
    print(f"[cors] origin regex   : {CORS_ORIGIN_REGEX or '(none)'}")

    try:
        _ensure_schema()
        db = SessionLocal()
        try:
            print(f"[compliance] scraped jobs purged: {purge_scraped_jobs(db)}")
        finally:
            db.close()
    except Exception:
        # A database hiccup must not stop the service from booting.
        logger.warning("Schema check failed; continuing", exc_info=True)

    # Daemon thread: returns immediately, so the port binds right away.
    threading.Thread(target=_preload_model, daemon=True).start()


@app.get("/")
def health_check():
    return {
        "status": "ok",
        "service": "jobmatch-bd-api",
        "cors_origins": CORS_ORIGINS,
        "cors_origin_regex": CORS_ORIGIN_REGEX,
    }
