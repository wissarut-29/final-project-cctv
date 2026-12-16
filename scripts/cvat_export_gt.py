"""
ดึงเฉลยการติดตามจาก CVAT (รูปแบบ MOT 1.1) ทุกงานในโปรเจกต์ tracking-gt มาไว้ที่ results/tracking/gt/<clip>.txt

    $env:CVAT_TOKEN = "..."      # สร้างด้วย docker exec cvat_server bash -ic "python3 ~/manage.py drf_create_token <user>"
    python scripts/cvat_export_gt.py [--url http://localhost:8080] [--only climb_074 walk_235]

ดึงเฉพาะงานที่ตั้งสถานะ (state) เป็น completed ในหน้าเว็บ เว้นแต่ใส่ --all
"""
import argparse
import io
import os
import sys
import time
import zipfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
GT_DIR = ROOT / "results" / "tracking" / "gt"
FMT = "MOT 1.1"


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8080")
    ap.add_argument("--project", default="tracking-gt")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--all", action="store_true", help="ดึงทุกงาน แม้ยังไม่ completed")
    a = ap.parse_args()
    token = os.environ.get("CVAT_TOKEN")
    if not token:
        sys.exit("ยังไม่ได้ตั้งค่า CVAT_TOKEN")
    s = requests.Session()
    s.headers["Authorization"] = "Token " + token
    api = a.url.rstrip("/") + "/api"

    def get(path, **params):
        r = s.get(api + path, params=params, timeout=60)
        r.raise_for_status()
        return r.json()

    projects = get("/projects", name=a.project)["results"]
    if not projects:
        sys.exit(f"ไม่พบโปรเจกต์ {a.project}")
    tasks = get("/tasks", project_id=projects[0]["id"], page_size=100)["results"]
    GT_DIR.mkdir(parents=True, exist_ok=True)
    for t in sorted(tasks, key=lambda t: t["name"]):
        if a.only and t["name"] not in a.only:
            continue
        jobs = get("/jobs", task_id=t["id"])["results"]
        done = all(j["state"] == "completed" for j in jobs)
        if not done and not a.all:
            print(f"{t['name']:10s} ข้าม (ยังไม่ completed)")
            continue
        r = s.post(f"{api}/tasks/{t['id']}/dataset/export", params={"format": FMT, "save_images": "false"},
                   timeout=60)
        r.raise_for_status()
        rq = r.json()["rq_id"]
        while (d := get(f"/requests/{rq}"))["status"] not in ("finished", "failed"):
            time.sleep(1)
        if d["status"] == "failed":
            sys.exit(f"{t['name']}: export ล้มเหลว {d.get('message')}")
        z = s.get(d["result_url"], timeout=120)
        z.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(z.content)) as zz:
            txt = zz.read("gt/gt.txt")
        (GT_DIR / f"{t['name']}.txt").write_bytes(txt)
        print(f"{t['name']:10s} {len(txt.splitlines()):5d} กรอบ -> {GT_DIR / (t['name'] + '.txt')}")


if __name__ == "__main__":
    main()
