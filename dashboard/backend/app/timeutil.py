"""เก็บเวลาเป็น UTC แบบไม่มี tzinfo ในฐานข้อมูล (ใช้ได้ทั้ง SQLite และ PostgreSQL) แสดงผลเป็น +07:00 ที่หน้าเว็บ."""
from datetime import datetime, timedelta, timezone

BKK = timezone(timedelta(hours=7))


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def iso(dt: datetime | None) -> str | None:
    return None if dt is None else dt.replace(microsecond=dt.microsecond // 1000 * 1000).isoformat() + "Z"


def bkk_day_start(dt: datetime | None = None) -> datetime:
    """จุดเริ่มวันตามเวลาไทย คืนค่าเป็น UTC naive."""
    local = (dt or now()).replace(tzinfo=timezone.utc).astimezone(BKK)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(timezone.utc).replace(tzinfo=None)
