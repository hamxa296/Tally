from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.security import decode_token

bearer = HTTPBearer(auto_error=False)


def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    """Every protected route depends on this, so every query can be scoped to the user (NFR-SEC-03)."""
    claims = decode_token(creds.credentials) if creds else None
    user = db.get(User, claims[0]) if claims else None
    if user is None or claims[1] != (user.token_version or 0):  # signed out everywhere since
        user = None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in", headers={"WWW-Authenticate": "Bearer"})
    return user
