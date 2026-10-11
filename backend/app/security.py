"""รหัสผ่าน/PIN ใช้ scrypt (มาตรฐานใน Python) · session เป็น token ทึบ เก็บแค่ sha256 ในฐานข้อมูล (สเปก §13.2)."""
import hashlib
import hmac
import os
import secrets
from datetime import timedelta

from .timeutil import now

LOCK_AFTER = 5
LOCK_MINUTES = 15


def hash_secret(secret: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(secret.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_secret(secret: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, salt_hex, digest_hex = stored.split("$")
    digest = hashlib.scrypt(secret.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
    return hmac.compare_digest(digest.hex(), digest_hex)


def new_session_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, token_id(token)


def token_id(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def weak_pin(pin: str) -> str | None:
    """คืนเหตุผลถ้า PIN ใช้ไม่ได้ (6 หลัก, ไม่ซ้ำตัวเดียว, ไม่เรียงต่อกัน)."""
    if len(pin) != 6 or not pin.isdigit():
        return "PIN ต้องเป็นตัวเลข 6 หลัก"
    if len(set(pin)) == 1:
        return "PIN ห้ามเป็นเลขซ้ำกันทั้งหมด"
    digits = [int(c) for c in pin]
    steps = {b - a for a, b in zip(digits, digits[1:])}
    if steps in ({1}, {-1}):
        return "PIN ห้ามเป็นเลขเรียงต่อกัน"
    return None


def lock_time():
    return now() + timedelta(minutes=LOCK_MINUTES)
