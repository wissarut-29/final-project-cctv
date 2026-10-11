"""คำสั่งดูแลระบบที่เครื่องแม่ข่าย (ไม่มีหน้า setup เปิดทิ้งไว้ · ข้อตกลงของโปรเจกต์ ข้อ 3)

python -m app.cli create-owner
python -m app.cli reset-pin <username>
python -m app.cli reset-password <username>
"""
import getpass
import sys

from sqlalchemy import select

from . import models  # noqa: F401
from .db import Base, SessionLocal, engine
from .models import User
from .security import hash_secret, weak_pin


def _ask_pin() -> str:
    while True:
        pin = getpass.getpass("PIN 6 หลัก: ")
        why = weak_pin(pin)
        if why:
            print(why)
            continue
        if getpass.getpass("ยืนยัน PIN: ") == pin:
            return pin
        print("PIN ไม่ตรงกัน")


def _ask_password() -> str:
    while True:
        pw = getpass.getpass("รหัสผ่าน (อย่างน้อย 10 ตัว): ")
        if len(pw) >= 10 and getpass.getpass("ยืนยันรหัสผ่าน: ") == pw:
            return pw
        print("รหัสผ่านสั้นเกินไปหรือไม่ตรงกัน")


def main(argv):
    Base.metadata.create_all(engine)
    cmd = argv[1] if len(argv) > 1 else ""
    with SessionLocal() as db:
        if cmd == "create-owner":
            username = input("ชื่อผู้ใช้: ").strip()
            if db.scalars(select(User).where(User.username == username)).first():
                sys.exit("มีชื่อผู้ใช้นี้แล้ว")
            u = User(username=username, display_name=input("ชื่อที่แสดง: ").strip() or username, role="owner",
                     password_hash=hash_secret(_ask_password()), pin_hash=hash_secret(_ask_pin()))
            db.add(u)
        elif cmd in ("reset-pin", "reset-password") and len(argv) > 2:
            u = db.scalars(select(User).where(User.username == argv[2])).first()
            if not u:
                sys.exit("ไม่พบผู้ใช้")
            if cmd == "reset-pin":
                u.pin_hash, u.failed_pin_count, u.pin_locked_until = hash_secret(_ask_pin()), 0, None
            else:
                u.password_hash, u.failed_login_count, u.locked_until = hash_secret(_ask_password()), 0, None
        else:
            sys.exit(__doc__)
        db.commit()
        print("เรียบร้อย")


if __name__ == "__main__":
    main(sys.argv)
