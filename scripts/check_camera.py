"""
ตรวจกล้องก่อนรัน src/live.py: ต่อ RTSP ได้ไหม ภาพขนาดเท่าไร ได้กี่ FPS
แล้วบันทึกภาพไว้ใช้วัดแนวรั้ว (FENCE)

    python scripts/check_camera.py                  # ใช้ RTSP_URL และ FENCE จาก .env
    python scripts/check_camera.py --source rtsp://USER:PASS@192.168.1.50:554/stream2
    python scripts/check_camera.py --fence "0,420;1280,380"     # ลองวาดแนวรั้วดูก่อนใส่ .env

ไฟล์ที่ได้ (results/camera_check/<cam>/):
    frame.jpg   ภาพจริงจากกล้อง
    grid.jpg    ภาพเดียวกันพร้อมเส้นตารางและพิกัดทุก 100 px ใช้อ่านพิกัดปลายแนวรั้ว
    fence.jpg   ภาพพร้อมแนวรั้วสีแดง (ถ้าตั้ง FENCE หรือ --fence) ไว้ตรวจว่าวางถูกที่
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
import cv2  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from live import load_env, mask_url, parse_points  # noqa: E402


def open_source(src: str):
    if Path(src).exists():
        return cv2.VideoCapture(src)
    return cv2.VideoCapture(src, cv2.CAP_FFMPEG,
                            [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 10000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 10000])


def draw_grid(img, step=100):
    g = img.copy()
    H, W = g.shape[:2]
    for x in range(0, W, step):
        cv2.line(g, (x, 0), (x, H), (0, 255, 255), 1)
        cv2.putText(g, str(x), (x + 2, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1, cv2.LINE_AA)
    for y in range(0, H, step):
        cv2.line(g, (0, y), (W, y), (0, 255, 255), 1)
        cv2.putText(g, str(y), (2, y - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1, cv2.LINE_AA)
    return g


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_env(ROOT / ".env")
    ap = argparse.ArgumentParser(description="ตรวจกล้อง RTSP และบันทึกภาพไว้วัดแนวรั้ว")
    ap.add_argument("--source", default=os.environ.get("RTSP_URL"))
    ap.add_argument("--cam", default=os.environ.get("CAM_ID", "tapo1"))
    ap.add_argument("--fence", default=os.environ.get("FENCE"))
    ap.add_argument("--seconds", type=float, default=5.0, help="วัด FPS นานกี่วินาที")
    a = ap.parse_args()
    if not a.source:
        sys.exit("ไม่ได้ระบุกล้อง: ตั้ง RTSP_URL ใน .env หรือใช้ --source")

    print(f"กำลังต่อ {mask_url(a.source)} ...")
    t0 = time.perf_counter()
    cap = open_source(a.source)
    if not cap.isOpened():
        sys.exit("ต่อไม่ได้ ตรวจ: IP กล้อง / Camera Account (ไม่ใช่รหัส TP-Link) / server ต่อถึงวง LAN ของกล้องไหม "
                 "(ลอง ping IP กล้องจาก server) / พอร์ต 554")
    ok, frame = cap.read()
    if not ok:
        sys.exit("ต่อได้แต่อ่านภาพไม่ได้ (รหัสผิดมักเป็นแบบนี้ หรือกล้องจำกัดจำนวนผู้ดูพร้อมกัน ลองปิดแอป Tapo)")
    t_open = time.perf_counter() - t0
    H, W = frame.shape[:2]

    n, t1 = 0, time.perf_counter()
    is_file = Path(a.source).exists()   # ไฟล์อ่านได้เร็วเกินจริง ใช้ FPS ของไฟล์แทนการวัด
    while not is_file and time.perf_counter() - t1 < a.seconds:
        ok, f = cap.read()
        if not ok:
            print("เตือน: ภาพขาดระหว่างวัด FPS")
            break
        frame, n = f, n + 1
    fps = cap.get(cv2.CAP_PROP_FPS) if is_file else n / (time.perf_counter() - t1)
    cap.release()

    out = ROOT / "results" / "camera_check" / a.cam
    out.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out / "frame.jpg"), frame)
    cv2.imwrite(str(out / "grid.jpg"), draw_grid(frame))
    print(f"ต่อได้ใน {t_open:.1f} วินาที  ภาพ {W}x{H}  {fps:.1f} FPS (วัด {a.seconds:.0f} วินาที)")
    print(f"บันทึกภาพแล้ว: {out.relative_to(ROOT)}/frame.jpg, grid.jpg")

    try:
        fence = parse_points(a.fence)
    except ValueError as e:
        sys.exit(f"FENCE ผิดรูปแบบ: {e}")
    if fence:
        bad = [p for p in fence if not (0 <= p[0] <= W and 0 <= p[1] <= H)]
        if bad:
            print(f"เตือน: จุดแนวรั้วอยู่นอกภาพ {bad} (ภาพขนาด {W}x{H} ถ้าเปลี่ยน stream1/stream2 ต้องวัดใหม่)")
        img = frame.copy()
        pts = [(int(x), int(y)) for x, y in fence]
        for p, q in zip(pts, pts[1:]):
            cv2.line(img, p, q, (0, 0, 255), max(2, W // 400))
        cv2.imwrite(str(out / "fence.jpg"), img)
        print(f"วาดแนวรั้วแล้ว: {out.relative_to(ROOT)}/fence.jpg  ตรวจว่าเส้นแดงทับแนวรั้วจริง")
    else:
        print("ยังไม่ได้ตั้ง FENCE: เปิด grid.jpg อ่านพิกัดจุดบนแนวรั้ว (ซ้ายไปขวา) แล้วใส่ .env เช่น FENCE=0,420;1280,380")
    if fps < 8:
        print("เตือน: FPS ต่ำ ลองใช้ stream2 หรือดูสัญญาณ WiFi ของกล้อง")


if __name__ == "__main__":
    main()
