import hashlib
import hmac
import os
import time
import base64
import json
from typing import Optional


SECRET_KEY = os.getenv("AUTH_SECRET_KEY", "infobot-secret-change-in-production-xyz123")


def _hash_password(password: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 260_000)
    return base64.b64encode(dk).decode()


def hash_password(password: str) -> str:
    salt = base64.b64encode(os.urandom(16)).decode()
    hashed = _hash_password(password, salt)
    return f"{salt}:{hashed}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, hashed = stored.split(":", 1)
        return hmac.compare_digest(_hash_password(password, salt), hashed)
    except Exception:
        return False


def create_token(user_id: str, username: str, expires_in: int = 86400 * 7) -> str:
    payload = {"sub": user_id, "username": username, "exp": int(time.time()) + expires_in}
    data = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    sig = hmac.new(SECRET_KEY.encode(), data.encode(), hashlib.sha256).hexdigest()
    return f"{data}.{sig}"


def verify_token(token: str) -> Optional[dict]:
    try:
        data, sig = token.rsplit(".", 1)
        expected = hmac.new(SECRET_KEY.encode(), data.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(base64.urlsafe_b64decode(data).decode())
        if payload.get("exp", 0) < int(time.time()):
            return None
        return payload
    except Exception:
        return None