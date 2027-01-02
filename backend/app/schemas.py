from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app import jobclean
from app import llm as _llm

from app.job_filters import JobFilters


# ---------- Profile ----------

class ProfileBase(BaseModel):
    name: str = ""
    email: str = ""
    education: str = ""
    skills: str = ""       # "Python, C#, ASP.NET Core, SQL, Machine Learning"
    interests: str = ""
    experience: str = ""
    location: str = ""


class ProfileCreate(ProfileBase):
    """What PUT /profile accepts. The limits match the columns (Postgres refuses
    longer values with a 500) and keep matching cheap, since every job is scored
    against the whole text. ProfileOut has no limits, so older long rows still load."""
    name: str = Field(default="", max_length=200)
    email: str = Field(default="", max_length=255)
    education: str = Field(default="", max_length=200)
    skills: str = Field(default="", max_length=5_000)
    interests: str = Field(default="", max_length=2_000)
    experience: str = Field(default="", max_length=10_000)
    location: str = Field(default="", max_length=200)


class CVInfoOut(BaseModel):
    """About the saved CV, never its content (download it with GET /profile/{id}/cv)."""
    model_config = ConfigDict(from_attributes=True)
    filename: str
    size_bytes: int
    uploaded_at: datetime


class ProfileOut(ProfileBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    cv: CVInfoOut | None = None
    # Set when the profile is linked to a Google account (read-only: not in
    # ProfileCreate, so PUT /profile can't change it).
    google_email: str = ""
    # The login email of an email/password account ("" for none).
    account_email: str | None = ""
    # True for a profile from before accounts: the frontend asks to create one.
    is_anonymous: bool = False
    # AI features: whether this server has them, and when the user agreed.
    ai_available: bool = Field(default_factory=lambda: _llm.available())
    ai_consent_at: datetime | None = None
    # Change with PUT /profile/{id}/filters.
    job_filters: JobFilters = JobFilters()

    @field_validator("job_filters", mode="before")
    @classmethod
    def _parse_saved_filters(cls, value):
        return JobFilters.from_stored(value) if isinstance(value, str) or value is None else value


class ProfileCreatedOut(ProfileOut):
    # Shown only once, in the response to POST /profile. The client sends it
    # back as the X-Profile-Token header on every profile-scoped request.
    access_token: str


class GoogleLoginIn(BaseModel):
    # The ID token (JWT) from Google Identity Services' sign-in callback.
    credential: str
    # Optional: the profile this browser already has, to keep it when the
    # Google account has no profile yet. Needs a matching X-Profile-Token.
    profile_id: int | None = None


class GoogleLoginOut(ProfileCreatedOut):
    # True when this sign-in created a brand-new, empty profile, so the
    # frontend can ask for a CV next.
    is_new: bool
    # Always null: the refresh token travels only in an httpOnly
    # cookie (app/refresh_cookie.py), never in JSON/localStorage.
    refresh_token: str | None = None


class RefreshIn(BaseModel):
    # Optional legacy/non-browser transport; browsers use the cookie.
    refresh_token: str = Field(default="", max_length=200)


class RefreshOut(BaseModel):
    profile_id: int
    access_token: str
    refresh_token: str | None = None  # cookie-only, see above


# ---------- Email/password accounts (routers/account.py) ----------

Password = Field(min_length=10, max_length=128)


class SignupIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Password
    # The user confirms they are 18 or older (terms of use, design doc §13).
    adult: Literal[True]
    # Optional: this browser's anonymous profile, kept if X-Profile-Token opens it.
    profile_id: int | None = None


class LoginIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=128)


class EmailIn(BaseModel):
    email: str = Field(max_length=320)


class TokenIn(BaseModel):
    token: str = Field(max_length=200)


class VerifyIn(TokenIn):
    # The password chosen at sign-up (see routers/account.py verify_email).
    password: str = Field(max_length=128)


class ResetPasswordIn(TokenIn):
    password: str = Password


class DeleteAccountIn(BaseModel):
    confirm: str
    password: str = ""


class CVParseOut(BaseModel):
    raw_text_preview: str
    skills: list[str]
    education_guess: str | None
    # Read from the CV's contact block; only saved when the profile had none.
    name_guess: str = ""
    location_guess: str = ""


# ---------- Job ----------

class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    company: str
    description: str
    location: str
    source_url: str
    source: str = ""
    apply_url: str = ""
    source_attribution_url: str = ""
    created_at: datetime
    deadline: date | None = None
    # Best guesses from the text (app/job_facts.py); None = the posting doesn't say.
    job_type: str | None = None
    work_mode: str | None = None
    min_years: int | None = None

    # Rows stored before app/jobclean.py was used at fetch time still hold "&#038;" and styled letters.
    @field_validator("title", mode="after")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        return jobclean.clean_title(value)

    @field_validator("source_url", "apply_url", "source_attribution_url", mode="after")
    @classmethod
    def _safe_url(cls, value: str) -> str:
        # Feed data is untrusted: only http(s) links may reach the browser,
        # never javascript:/data: hrefs (stored XSS on click).
        from urllib.parse import urlparse

        value = (value or "").strip()
        return value if urlparse(value).scheme in ("http", "https") else ""

    @field_validator("company", "location", mode="after")
    @classmethod
    def _clean(cls, value: str) -> str:
        return jobclean.clean_text(value)


# ---------- Match ----------

class MatchBreakdown(BaseModel):
    semantic_similarity: float
    skill_overlap: float
    education_match: float
    experience_match: float
    location_match: float


class MatchOut(BaseModel):
    job: JobOut
    overall_score: float
    breakdown: MatchBreakdown
    matched_skills: list[str]
    missing_skills: list[str]
    explanation: str


# ---------- Shortlist ----------

class ShortlistCreate(BaseModel):
    profile_id: int
    job_id: int
    # saved | shortlisted | not_interested | applied | interview | offer | rejected
    status: str = "shortlisted"


class ShortlistUpdate(BaseModel):
    """Fields left out stay as they are; next_step_date: null clears it."""
    status: str | None = None
    notes: str | None = Field(None, max_length=5000)
    next_step: str | None = Field(None, max_length=200)
    next_step_date: date | None = None


class ShortlistOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    job: JobOut
    status: str
    created_at: datetime
    applied_at: datetime | None = None
    notes: str = ""
    next_step: str = ""
    next_step_date: date | None = None
