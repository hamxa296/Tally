"""Application settings, read from environment variables (see .env.example)."""
import os
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DB = "sqlite:///./tally.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="TALLY_", extra="ignore")

    # SQLite for local development and tests; PostgreSQL URL in production.
    database_url: str = DEFAULT_DB
    # Secret used to sign session tokens. MUST be overridden in production.
    secret_key: str = "dev-only-insecure-key-change-me-in-production"
    # REQ-AUTH-03: sessions expire after 7 days of inactivity (token is re-issued on use).
    session_days: int = 7
    # Origin of the React client allowed by CORS (NFR / 3.4).
    frontend_origin: str = "http://localhost:5173"

    # SC-05: bank alerts are forwarded to one Gmail inbox, <inbox_user>+<token>@gmail.com,
    # which the backend reads over IMAP when the scheduler calls /internal/poll-inbox.
    inbox_address: str = "tallyapp.inbox@gmail.com"
    imap_host: str = "imap.gmail.com"
    smtp_host: str = "smtp.gmail.com"  # sends password reset codes from inbox_address (same app password)
    imap_password: str = ""          # Gmail app password for inbox_address; empty disables polling
    poll_batch: int = 200            # max emails per poll, keeps one run well under the function time limit
    cron_secret: str = ""            # shared secret the scheduler sends in X-Cron-Secret; empty disables
    # Require a passing DKIM signature from the bank's domain on every forwarded alert (TBD-3).
    require_dkim: bool = True

    # Instant delivery (optional): Gmail push via Google Cloud Pub/Sub. Gmail tells Pub/Sub when the
    # inbox changes, Pub/Sub POSTs /internal/gmail/push, and that runs the same poll right away.
    # The scheduler keeps polling as a fallback, and renews Gmail's watch daily.
    # Ask Tally (REQ-AI-01..06): Groq, one call per message. Empty key = the assistant is hidden.
    groq_api_key: str = ""
    assistant_model: str = "openai/gpt-oss-120b"          # ~500 tokens/s on Groq; much better at following the format
    assistant_fallback_model: str = "openai/gpt-oss-20b"  # faster, used when the first is rate-limited, slow or down
    assistant_timeout_s: float = 8.0
    transcribe_model: str = "whisper-large-v3-turbo"  # voice notes (REQ-AI-07)
    speech_model: str = "canopylabs/orpheus-v1-english"  # replies out loud (REQ-AI-17); empty = the phone's own voice only
    speech_voice: str = "hannah"
    groq_base_url: str = "https://api.groq.com/openai/v1"  # tests point this at a fake server
    # Web Push (REQ-NOT-03). Generate once with `python -m scripts.vapid`; empty = in-app notifications only.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""          # empty = mailto: the inbox address
    google_client_id: str = ""       # Sign in with Google (web client ID); empty = button hidden
    gmail_client_id: str = ""        # OAuth client for the inbox account (scope gmail.metadata only)
    gmail_client_secret: str = ""
    gmail_topic: str = ""            # projects/<project>/topics/<topic>
    gmail_push_audience: str = ""    # audience set on the push subscription (usually the push URL)
    gmail_push_account: str = ""     # service account Pub/Sub signs push requests as

    @model_validator(mode="after")
    def _platform_database(self):
        """On Vercel with the Supabase (or Neon) integration, the database URL arrives as POSTGRES_URL,
        so nobody has to copy the database password by hand. TALLY_DATABASE_URL still wins if set."""
        if self.database_url == DEFAULT_DB:
            self.database_url = os.environ.get("POSTGRES_URL") or os.environ.get("DATABASE_URL") or DEFAULT_DB
        # No TALLY_SECRET_KEY set: derive one from the database password the integration already keeps
        # secret, so a deploy needs no hand-copied secrets. Rotating that password signs everyone out.
        if self.secret_key.startswith("dev-only") and os.environ.get("POSTGRES_PASSWORD"):
            import hashlib
            self.secret_key = hashlib.sha256(b"tally-session-key:" + os.environ["POSTGRES_PASSWORD"].encode()).hexdigest()
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
