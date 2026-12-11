"""ล็อกอินด้วย session id ทึบใน cookie (httpOnly, SameSite=Lax) + PIN สำหรับการลดการป้องกัน (สเปก §13.3)."""
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import AuthSession, User
from .security import LOCK_AFTER, lock_time, new_session_token, token_id, verify_secret
from .services import audit
from .timeutil import now

COOKIE = "sid"


def err(status: int, code: str, message: str):
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def client_ip(request: Request) -> str | None:
    # หลัง cloudflared ให้เชื่อ CF-Connecting-IP เฉพาะเมื่อมาจาก proxy ที่รู้จัก (ทำตอนติดตั้งจริง §13.4)
    return request.client.host if request.client else None


def start_session(db: Session, user: User, request: Request, response: Response):
    token, sid = new_session_token()
    db.add(AuthSession(id=sid, user_id=user.id, ip=client_ip(request), user_agent=(request.headers.get("user-agent") or "")[:256],
                       expires_at=now() + timedelta(days=settings.session_days)))
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=settings.cookie_secure,
                        max_age=settings.session_days * 86400, path="/")


def user_from_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    s = db.get(AuthSession, token_id(token))
    if s is None or s.revoked_at is not None or s.expires_at < now():
        return None
    s.last_used_at = now()
    u = db.get(User, s.user_id)
    return u if u and u.active else None


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    u = user_from_token(db, request.cookies.get(COOKIE))
    if u is None:
        raise err(401, "UNAUTHENTICATED", "ต้องเข้าสู่ระบบก่อน")
    db.commit()
    return u


def require_role(*roles):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise err(403, "FORBIDDEN", "บัญชีนี้ไม่มีสิทธิ์ทำรายการนี้")
        return user
    return dep


# ผู้ใช้สั่ง 11 ธ.ค. 69: ใช้ PIN แค่ตอนปิด/ยกเลิกไซเรน (+ เปลี่ยน PIN ด้วย PIN เดิม) · จุดอื่นไม่ถาม แต่ยังบันทึก audit ตามเดิม
PIN_ACTIONS = {"siren.silence", "siren.cancel", "auth.pin_change"}


def check_pin(db: Session, user: User, pin: str | None, request: Request, action: str):
    """ต้องกรอกทุกครั้ง · ผิด 5 ครั้ง ล็อก 15 นาที (ตัวนับต่อบัญชี) · ห้ามเก็บค่า PIN ลง log.
    action ที่ไม่อยู่ใน PIN_ACTIONS ผ่านเลย (ไม่ต้องส่ง pin)"""
    if action not in PIN_ACTIONS:
        return
    if user.pin_locked_until and user.pin_locked_until > now():
        raise err(423, "PIN_LOCKED", "ใส่ PIN ผิดหลายครั้ง บัญชีนี้ใส่ PIN ไม่ได้ชั่วคราว 15 นาที")
    if not pin or not verify_secret(pin, user.pin_hash):
        user.failed_pin_count += 1
        audit(db, user.id, "auth.pin_fail", action, ip=client_ip(request))
        if user.failed_pin_count >= LOCK_AFTER:
            user.pin_locked_until, user.failed_pin_count = lock_time(), 0
            audit(db, user.id, "auth.lockout", "pin", ip=client_ip(request))
        db.commit()
        raise err(403, "PIN_INVALID", "PIN ไม่ถูกต้อง")
    user.failed_pin_count = 0
