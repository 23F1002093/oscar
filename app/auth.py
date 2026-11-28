"""Single-user login for server deployments.

- DASHBOARD_PASSWORD set   -> every page needs a login (signed, HttpOnly cookie). Webhooks stay open
                              (they're protected by their own per-meeting secret).
- DASHBOARD_PASSWORD empty -> laptop mode: the dashboard only answers requests from this computer.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time
from collections import defaultdict

from fastapi import Request

from .config import get_settings

COOKIE = "pa_session"
PUBLIC_PATHS = ("/webhooks/", "/static/", "/login", "/healthz")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "testserver"}

_fallback_secret = secrets.token_hex(32)
_failures: dict[str, list[float]] = defaultdict(list)
MAX_FAILURES, WINDOW = 8, 15 * 60


def login_enabled() -> bool:
    s = get_settings()
    return bool(s.dashboard_password or s.dashboard_password_hash)


PBKDF2_ITERATIONS = 600_000


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Store this instead of the password: pbkdf2:<iterations>:<salt hex>:<hash hex>."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2:{iterations}:{salt.hex()}:{digest.hex()}"


def _matches(password: str) -> bool:
    s = get_settings()
    if s.dashboard_password_hash:
        try:
            scheme, iterations, salt, expected = s.dashboard_password_hash.split(":")
            if scheme != "pbkdf2":
                return False
            got = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
            return hmac.compare_digest(got.hex(), expected)
        except ValueError:
            logging.error("DASHBOARD_PASSWORD_HASH is malformed")
            return False
    return hmac.compare_digest(password.encode(), s.dashboard_password.encode())


def _secret() -> bytes:
    s = get_settings().session_secret
    if not s:
        # Works, but everyone is logged out when the app restarts. Set SESSION_SECRET on the server.
        return _fallback_secret.encode()
    return s.encode()


def _sign(value: str) -> str:
    return hmac.new(_secret(), value.encode(), hashlib.sha256).hexdigest()


def make_cookie() -> str:
    expires = int(time.time()) + get_settings().session_days * 86400
    return f"{expires}.{_sign(str(expires))}"


def valid_cookie(value: str | None) -> bool:
    if not value or "." not in value:
        return False
    expires, sig = value.split(".", 1)
    if not expires.isdigit() or int(expires) < time.time():
        return False
    return hmac.compare_digest(sig, _sign(expires))


def is_local(request: Request) -> bool:
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].lower()
    forwarded = request.headers.get("x-forwarded-for") or request.headers.get("x-forwarded-host")
    return host in LOCAL_HOSTS and not forwarded


def client_ip(request: Request) -> str:
    # Behind Caddy, uvicorn's --proxy-headers already puts the real visitor IP here.
    # Don't read X-Forwarded-For ourselves: anyone can fake it to dodge the lockout.
    return request.client.host if request.client else "?"


def too_many_failures(ip: str) -> bool:
    now = time.time()
    _failures[ip] = [t for t in _failures[ip] if now - t < WINDOW]
    return len(_failures[ip]) >= MAX_FAILURES


def check_password(ip: str, password: str) -> bool:
    ok = _matches(password)
    if not ok:
        _failures[ip].append(time.time())
        logging.warning("failed login from %s", ip)
    else:
        _failures.pop(ip, None)
    return ok


def cookie_secure() -> bool:
    return get_settings().public_base_url.startswith("https://") and login_enabled()
