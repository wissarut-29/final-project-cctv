"""รัน Backend บนเครื่อง (SQLite dev) โดยอ่านเฉพาะค่า LINE_* จาก env/api.env · ใช้ทดสอบส่ง LINE / webhook จริง
python tools/run_local_line.py [พอร์ต]"""
import os
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
for line in (ROOT / "env" / "api.env").read_text(encoding="utf-8").splitlines():
    k, _, v = line.partition("=")
    if k.startswith("LINE_") and v:
        os.environ.setdefault(k, v)
sys.path.insert(0, str(ROOT / "backend"))
uvicorn.run("app.main:app", host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8000)
