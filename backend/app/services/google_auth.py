"""Verify Google ID tokens from the Sign in with Google button (REQ-AUTH-05).

The token is a JWT signed by Google. We check the signature against Google's published keys,
that it was issued for our client ID, that it hasn't expired, and that Google verified the email.
"""
import jwt

JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("accounts.google.com", "https://accounts.google.com")
_jwks = jwt.PyJWKClient(JWKS_URL, cache_keys=True, lifespan=6 * 3600)


class InvalidToken(Exception):
    pass


def verify(token: str, client_id: str) -> tuple[str, str | None]:
    """Return (email, name) from a valid token, or raise InvalidToken."""
    try:
        key = _jwks.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=client_id,
                            options={"require": ["exp", "iss", "aud", "email"]}, leeway=30)
    except (jwt.PyJWTError, ValueError) as exc:
        raise InvalidToken(str(exc)) from exc
    if claims.get("iss") not in ISSUERS:
        raise InvalidToken("wrong issuer")
    if claims.get("email_verified") is not True:
        raise InvalidToken("email not verified by Google")
    name = (claims.get("name") or "").strip() or None
    return str(claims["email"]).lower(), name[:120] if name else None
