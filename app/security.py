"""Small security helpers: tracking tokens and privacy-preserving hashes."""

import hashlib
import hmac
import secrets

from app.config import get_settings


def new_tracking_token() -> str:
    """A random, unguessable token for the reporter's private status link."""
    return secrets.token_urlsafe(16)


def hash_token(token: str) -> str:
    """We store only the hash of a tracking token, never the token itself."""
    return hashlib.sha256(token.encode()).hexdigest()


def private_hash(value: str) -> str:
    """Hash an IP address or phone number with our secret key.

    A keyed hash (HMAC) lets us count "same IP" or "same phone" for rate limits
    without storing the real value. Without the key, the hash can't be reversed
    by simply trying every possible phone number.
    """
    key = get_settings().secret_key.encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()
