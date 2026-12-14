"""Multi-user authentication, scopes and limits for RIS Online (P7.16).

* Passwords: scrypt (n=2^14, r=8, p=1, 16-byte salt) from the standard library; compared in constant time.
* Sessions: random bearer tokens (32 bytes); only their SHA-256 is stored, with a 12-hour expiry.
* Scopes: ``ris.scimem.db.visible_scopes`` decides what a user may read; network location (LAN, Tailscale) never
  grants anything: every API route except login and the static page requires a valid token.
* Limits: 120 requests per minute per user (in memory), and at most ``DAILY_ANALYSES`` new analysis jobs per user per
  UTC day (cache hits and joined jobs are free).
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

TOKEN_HOURS = 12
REQUESTS_PER_MINUTE = 120
DAILY_ANALYSES = 30
_N, _R, _P = 2 ** 14, 8, 1


def hash_password(password: str) -> str:
    if len(password) < 10:
        raise ValueError("passwords need at least 10 characters")
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${h.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, want = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got.hex(), want)
    except (ValueError, TypeError):
        return False


def create_user(conn, user_id: str, display_name: str, password: str) -> None:
    with conn.transaction():
        conn.execute("INSERT INTO users(user_id, display_name, password_hash) VALUES (%s,%s,%s)",
                     (user_id, display_name, hash_password(password)))


def add_to_team(conn, team_id: str, name: str, user_id: str) -> None:
    with conn.transaction():
        conn.execute("INSERT INTO teams VALUES (%s,%s) ON CONFLICT DO NOTHING", (team_id, name))
        conn.execute("INSERT INTO team_members VALUES (%s,%s) ON CONFLICT DO NOTHING", (team_id, user_id))


ROLES = ("engineer",)  # engineer: may open the Studio (Engineering Console) inside RIS Online, from this machine


def grant_role(conn, user_id: str, role: str) -> None:
    if role not in ROLES:
        raise ValueError(f"unknown role {role!r}; roles: {', '.join(ROLES)}")
    if conn.execute("SELECT 1 FROM users WHERE user_id=%s", (user_id,)).fetchone() is None:
        raise ValueError(f"no such user: {user_id}")
    conn.execute("INSERT INTO user_roles (user_id, role) VALUES (%s, %s) ON CONFLICT DO NOTHING", (user_id, role))


def revoke_role(conn, user_id: str, role: str) -> None:
    conn.execute("DELETE FROM user_roles WHERE user_id=%s AND role=%s", (user_id, role))


def roles(conn, user_id: str | None) -> set[str]:
    if not user_id:
        return set()
    return {r["role"] for r in conn.execute("SELECT role FROM user_roles WHERE user_id=%s", (user_id,))}


def login(conn, user_id: str, password: str) -> str | None:
    row = conn.execute("SELECT password_hash, disabled FROM users WHERE user_id=%s", (user_id,)).fetchone()
    # same work whether or not the user exists, so timing does not reveal accounts
    ok = check_password(password, row["password_hash"] if row else hash_password("x" * 12))
    if not row or row["disabled"] or not ok:
        return None
    token = secrets.token_urlsafe(32)
    with conn.transaction():
        conn.execute("INSERT INTO api_tokens(token_sha256, user_id, expires_utc) VALUES (%s,%s, now() + %s * interval '1 hour')",
                     (hashlib.sha256(token.encode()).hexdigest(), user_id, TOKEN_HOURS))
    return token


def authenticate(conn, token: str | None) -> str | None:
    if not token or len(token) > 200:
        return None
    row = conn.execute("""SELECT t.user_id FROM api_tokens t JOIN users u USING (user_id)
                          WHERE t.token_sha256=%s AND t.expires_utc > now() AND NOT u.disabled""",
                       (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
    return row["user_id"] if row else None


def logout(conn, token: str) -> None:
    with conn.transaction():
        conn.execute("DELETE FROM api_tokens WHERE token_sha256=%s", (hashlib.sha256(token.encode()).hexdigest(),))


class RateLimiter:
    def __init__(self, per_minute: int = REQUESTS_PER_MINUTE):
        self.per_minute = per_minute
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.per_minute:
                return False
            q.append(now)
            return True


MAX_DAILY_ANALYSES = 10_000  # matches the CHECK constraint in migration 0006


def daily_limit(conn, user_id: str) -> int:
    """The user's daily analysis limit: their own setting, else DAILY_ANALYSES."""
    row = conn.execute("SELECT daily_analyses FROM users WHERE user_id=%s", (user_id,)).fetchone()
    return DAILY_ANALYSES if row is None or row["daily_analyses"] is None else int(row["daily_analyses"])


def set_daily_limit(conn, user_id: str, limit: int | None) -> None:
    """Set a user's limit; None restores the default. Only engineers and the operator call this."""
    if limit is not None and not (isinstance(limit, int) and not isinstance(limit, bool)
                                  and 0 <= limit <= MAX_DAILY_ANALYSES):
        raise ValueError(f"limit must be a whole number from 0 to {MAX_DAILY_ANALYSES}, or default")
    with conn.transaction():
        if conn.execute("UPDATE users SET daily_analyses=%s WHERE user_id=%s", (limit, user_id)).rowcount != 1:
            raise ValueError(f"unknown user {user_id!r}")


class BudgetExceeded(Exception):
    """The user's daily analysis budget is used up; raised before any new job is submitted."""


def analyses_today(conn, user_id: str) -> int:
    return conn.execute("""SELECT count(DISTINCT job_id) n FROM job_requests
                           WHERE user_id=%s AND created_utc >= date_trunc('day', now() AT TIME ZONE 'UTC')""",
                        (user_id,)).fetchone()["n"]
