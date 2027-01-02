from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.job_facts import job_facts


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    company: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    location: Mapped[str] = mapped_column(String(200), default="")
    source_url: Mapped[str] = mapped_column(String(500), default="")
    # Where the Apply button goes ("" = source_url). Himalayas requires its applicationLink unchanged.
    apply_url: Mapped[str] = mapped_column(String(500), default="", server_default="")
    # The page the "via <source>" link points to, as each source's terms require.
    source_attribution_url: Mapped[str] = mapped_column(String(500), default="", server_default="")
    # Where the job came from: "jsearch", "himalayas", "remoteok", "greenhouse:<slug>", "lever:<slug>",
    # "ashby:<slug>", "seed", or "legacy" for a job left over from the removed scrapers (app/compliance.py).
    source: Mapped[str] = mapped_column(String(40), default="", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    # Last day to apply, when the source says (see app/deadlines.py).
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    # Last time a fetch saw this posting still listed. NULL = only created_at.
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    # The day the source says it was posted; None when the source doesn't say (company boards).
    posted_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    # The description's embedding (float32 bytes), saved when jobs are fetched
    # so the Matches page only has to encode the profile. embedding_key is
    # embeddings.text_key() of the description it was made from, so an edited
    # description is re-encoded. Deferred: only matching needs it.
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    embedding_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Set when another open row is the same job (same title and employer from another source): this
    # copy is hidden from lists and matches (deadlines.open_jobs_filter) but kept for users' trackers.
    duplicate_of: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # Read from the text on demand (cached), see app/job_facts.py.
    @property
    def job_type(self) -> str | None:
        return job_facts(self.title, self.description).job_type

    @property
    def work_mode(self) -> str | None:
        return job_facts(self.title, self.description).work_mode

    @property
    def min_years(self) -> int | None:
        return job_facts(self.title, self.description).min_years


class FetchRun(Base):
    """
    One scheduled job run by the worker (a source fetch, or "maintenance").

    The worker reads the latest run per source from here to decide what is
    due, so restarting it doesn't fetch again early and spend the quota.
    """

    __tablename__ = "fetch_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(40), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    result: Mapped[str] = mapped_column(Text, default="")  # JSON summary
    error: Mapped[str] = mapped_column(Text, default="")


class Profile(Base):
    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(255), default="")
    education: Mapped[str] = mapped_column(String(200), default="")
    skills: Mapped[str] = mapped_column(Text, default="")  # raw comma-separated text
    interests: Mapped[str] = mapped_column(Text, default="")
    experience: Mapped[str] = mapped_column(Text, default="")
    location: Mapped[str] = mapped_column(String(200), default="")
    # SHA-256 of the secret token given out once at creation (see app/security.py).
    # NULL for profiles created before tokens existed: those can't be opened.
    access_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Google account ("sub" claim, stable per account) once the user signs in
    # with Google. Unique: one Google account = one profile.
    google_sub: Mapped[str | None] = mapped_column(
        String(255), nullable=True, unique=True, index=True
    )
    # Shown as "Signed in as …". Separate from `email`, which is the opt-in
    # address for match alerts, so signing in doesn't subscribe anyone.
    google_email: Mapped[str] = mapped_column(String(255), default="")
    # Saved filters (JSON of app.job_filters.JobFilters); also decide which
    # jobs the alert email lists. "" = none.
    job_filters: Mapped[str] = mapped_column(Text, default="")
    # The account: login email (lowercased), scrypt hash (app/passwords.py)
    # and when the email was proven. NULL account_email = an anonymous
    # profile from before accounts existed (app/routers/account.py).
    account_email: Mapped[str | None] = mapped_column(
        String(255), nullable=True, unique=True, index=True
    )
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # When the user agreed that AI features send their CV to the LLM provider.
    ai_consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    shortlist_entries: Mapped[list["Shortlist"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    login_tokens: Mapped[list["LoginToken"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    cv: Mapped["CVFile | None"] = relationship(
        back_populates="profile", cascade="all, delete-orphan", uselist=False
    )
    email_tokens: Mapped[list["EmailToken"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    cv_documents: Mapped[list["CVDocument"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    ai_usage: Mapped[list["AIUsage"]] = relationship(cascade="all, delete-orphan")

    @property
    def is_anonymous(self) -> bool:
        """A profile from before accounts: opened only by its browser's token."""
        return not self.account_email and not self.google_sub


class CVFile(Base):
    """
    The profile's uploaded CV: the PDF itself plus the text extracted from it.

    Kept in the database, not on disk: Render's free disk is wiped on every
    deploy and restart. One CV per profile; uploading again replaces it.
    """

    __tablename__ = "cv_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), unique=True, index=True)
    filename: Mapped[str] = mapped_column(String(255), default="cv.pdf")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    # deferred: loading a profile (every request) must not pull megabytes of PDF.
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    text: Mapped[str] = mapped_column(Text, default="", deferred=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    profile: Mapped["Profile"] = relationship(back_populates="cv")


class LoginToken(Base):
    """
    One per signed-in browser of a Google account.

    A profile's own access_token_hash only works for the browser that created
    it. Signing in with Google on a phone and a laptop gives each its own
    token here, so signing out on one doesn't sign out the other. Only the
    SHA-256 is stored, like access_token_hash.
    """

    __tablename__ = "login_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    profile: Mapped["Profile"] = relationship(back_populates="login_tokens")


class RefreshToken(Base):
    """
    Phase-2 refresh token (docs/operations/token-phase2.md), one family
    per sign-in/device. Only the SHA-256 is stored, like LoginToken.
    Rotating revokes the presented row and issues the next in the same
    family; presenting a revoked row revokes the whole family (reuse
    means the token was copied). Unused while REFRESH_TOKEN_ENABLED is
    off, which is the default.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    family_id: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    profile: Mapped["Profile"] = relationship(back_populates="refresh_tokens")


class Shortlist(Base):
    """
    A job someone saved or is applying to. Applications happen on the job's
    own site; this tracks where each one stands.
    """

    __tablename__ = "shortlist"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"))
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"))
    # saved | shortlisted | not_interested | applied | interview | offer | rejected
    status: Mapped[str] = mapped_column(String(30), default="saved")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    # Set the first time the status becomes applied (or later).
    applied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    next_step: Mapped[str] = mapped_column(String(200), default="")
    next_step_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Day a reminder email covered this entry, so it isn't sent twice.
    reminded_on: Mapped[date | None] = mapped_column(Date, nullable=True)

    profile: Mapped["Profile"] = relationship(back_populates="shortlist_entries")
    job: Mapped["Job"] = relationship()


class EmailToken(Base):
    """
    A link sent by email: "verify" (24 h) or "reset" (1 h, single use).
    Only the SHA-256 of the token is stored, like LoginToken.
    """

    __tablename__ = "email_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    profile: Mapped["Profile"] = relationship(back_populates="email_tokens")


class LoginAttempt(Base):
    """A failed login, for the per-email and per-IP limits (app/accounts.py)."""

    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    ip: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class SentEmail(Base):
    """One sent email, for the daily cap (app/notifications/outbox.py)."""

    __tablename__ = "sent_emails"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # account | digest
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class CVDocument(Base):
    """
    A structured CV (app/cvdoc.py). One "base" per profile, whose text also
    fills the profile's fields; up to 20 "tailored" copies for single jobs.
    """

    __tablename__ = "cv_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="My CV")
    kind: Mapped[str] = mapped_column(String(20), default="base")  # base | tailored
    template: Mapped[str] = mapped_column(String(20), default="classic")  # classic | modern | compact
    data: Mapped[str] = mapped_column(Text)  # CVData as JSON
    # SET NULL: removing a job (compliance purge, /jobs/clear) keeps the tailored CV.
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True)
    # The job text a tailored CV was made for, kept even if the job goes away.
    job_snapshot: Mapped[str] = mapped_column(Text, default="")
    # A tailored CV's AI changes (tailor.Tailored.review) as JSON, each with the person's decision; null otherwise.
    review: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    profile: Mapped["Profile"] = relationship(back_populates="cv_documents")


class AIUsage(Base):
    """One successful AI call (import or tailor), for the daily quotas."""

    __tablename__ = "ai_usage"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # import | tailor
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class CompanyBoard(Base):
    """A company's public job board to fetch (app/fetchers/feeds.py); managed by the admin."""

    __tablename__ = "company_boards"
    __table_args__ = (UniqueConstraint("kind", "slug"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # greenhouse | lever | ashby
    slug: Mapped[str] = mapped_column(String(100))
    company: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
