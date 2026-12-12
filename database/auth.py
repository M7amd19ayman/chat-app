"""
Password hashing helpers (owner: Student 4).

Why: the rubric checks that "passwords are not stored in plain text".
How: PBKDF2-HMAC-SHA256 from Python's standard library (no extra install).
  * A fresh random 16-byte SALT per user -> two users with the same
    password get different hashes, and precomputed tables are useless.
  * 200,000 ITERATIONS -> each guess costs an attacker ~0.1 s.
  * hmac.compare_digest -> constant-time compare (no timing leak).
"""

import hashlib
import hmac
import os
import secrets

ITERATIONS = 200_000      # cost factor; higher = slower to brute-force
SALT_BYTES = 16


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    """Return (hash_hex, salt_hex). Creates a new salt if none is given."""
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return digest.hex(), salt.hex()


def verify_password(password: str, hash_hex: str, salt_hex: str) -> bool:
    """True if `password` produces the stored hash with the stored salt."""
    candidate, _ = hash_password(password, salt_hex)
    return hmac.compare_digest(candidate, hash_hex)


def new_token() -> str:
    """Random, unguessable session token (32 bytes -> 43 url-safe chars)."""
    return secrets.token_urlsafe(32)
