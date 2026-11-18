"""Password hashing, session tokens and a simple sign-in rate limiter (SRS 4.1)."""
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import get_settings

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    # bcrypt only uses the first 72 bytes; truncate explicitly so long passwords don't error.
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode()[:72], hashed.encode())
    except ValueError:
        return False


def create_token(user_id: int, version: int = 0) -> str:
    """`tv` is the user's token version: bumping it signs out every device at once."""
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "tv": int(version or 0), "iat": now, "exp": now + timedelta(days=s.session_days)}
    return jwt.encode(payload, s.secret_key, algorithm=ALGORITHM)


def decode_token(token: str) -> tuple[int, int] | None:
    """(user_id, token_version), or None if the token is invalid or expired."""
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
        return int(payload["sub"]), int(payload.get("tv", 0))
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None


class RateLimiter:
    """In-memory limiter: max `limit` attempts per `window` seconds per key (REQ-AUTH-06).

    Fine for a single backend instance; swap for Redis if we ever run several.
    """

    def __init__(self, limit: int = 10, window: int = 15 * 60):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True

    def reset(self) -> None:
        self.hits.clear()

    # Note: on serverless each warm instance keeps its own counters, so the effective limit is
    # per instance. Good enough for brute-force slowing at our scale; use Redis if that changes.


login_limiter = RateLimiter()                    # per IP + email
ip_limiter = RateLimiter(limit=60, window=15 * 60)  # per IP, across all emails


def client_ip(request) -> str:
    """The caller's IP. On Vercel the platform sets x-real-ip / x-forwarded-for itself (clients can't spoof
    them there); elsewhere those headers are ignored because anyone could send them."""
    import os
    if os.environ.get("VERCEL"):
        ip = request.headers.get("x-real-ip") or request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if ip:
            return ip
    return request.client.host if request.client else "unknown"
