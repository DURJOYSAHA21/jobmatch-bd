"""
Password hashing with scrypt (standard library, memory-hard).

Stored as "scrypt$n$r$p$<salt b64>$<hash b64>", so the cost can be raised
later without breaking existing hashes.
"""
import base64
import hashlib
import secrets

_N, _R, _P = 2**14, 8, 1  # about 16 MB and ~50 ms per hash
_DUMMY = None  # a hash to check against when the account doesn't exist


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "$".join(
        ["scrypt", str(_N), str(_R), str(_P), base64.b64encode(salt).decode(), base64.b64encode(digest).decode()]
    )


def verify_password(password: str, stored: str | None) -> bool:
    """True if `password` matches. With no stored hash it still does the work,
    so a login for an unknown email takes as long as a wrong password."""
    global _DUMMY
    if not stored:
        _DUMMY = _DUMMY or hash_password(secrets.token_hex(8))
        stored, found = _DUMMY, False
    else:
        found = True
    try:
        _, n, r, p, salt, expected = stored.split("$")
        digest = hashlib.scrypt(
            password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32
        )
    except (ValueError, TypeError):
        return False
    return found and secrets.compare_digest(digest, base64.b64decode(expected))
