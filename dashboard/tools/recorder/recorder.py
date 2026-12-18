#!/usr/bin/env python3
"""ตัวอัดวิดีโอเก็บข้อมูลเทรน AI-IDS

  rec allow-camera            อนุญาตให้ต่อกล้องจริง (ใช้หลังเจ้าของบ้านตกลงแล้ว)
  rec deny-camera             ยกเลิกการอนุญาต
  rec start <ชื่อ> <นาที>      เริ่มอัด เช่น rec start climb 2
  rec stop                    หยุดอัด
  rec status                  ดูสถานะและพื้นที่

บันทึกสตรีมตรง ๆ (ไม่บีบอัดใหม่ ไม่เก็บเสียง) และหยุดเองเมื่อเต็มเพดาน
"""
import argparse, json, os, re, shutil, signal, subprocess, sys, threading, time
from pathlib import Path

HOME = Path.home()
DATA = Path(os.environ.get("REC_DATA", HOME / "aiids-dataset"))
MAX_GB = float(os.environ.get("REC_MAX_GB", 60))        # เพดานของโฟลเดอร์นี้
MIN_FREE_GB = float(os.environ.get("REC_MIN_FREE_GB", 100))  # ดิสก์เครื่องต้องเหลืออย่างน้อย
SEGMENT_SEC = int(os.environ.get("REC_SEGMENT_SEC", 600))
STALL_SEC = 60
MAX_MINUTES = 12 * 60
UNIT = "aiids-recorder.service"
ENV_FILE = os.environ.get("REC_ENV_FILE")  # ไฟล์ env ที่มี CAMERA_RTSP_URL (ไม่ใส่ที่อยู่จริงใน repo)
JOB, STATE, CAMERA_OK = DATA / ".job.json", DATA / ".state.json", DATA / ".camera_ok"
stopping = threading.Event()


def used_bytes():
    total = 0
    for root, _, files in os.walk(DATA):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except FileNotFoundError:
                pass
    return total


def over_limit():
    used, free = used_bytes() / 1e9, shutil.disk_usage(DATA).free / 1e9
    if used >= MAX_GB:
        return f"ใช้ครบเพดาน {MAX_GB:g} GB แล้ว ({used:.2f} GB)"
    if free < MIN_FREE_GB:
        return f"ดิสก์เครื่องเหลือ {free:.1f} GB ต่ำกว่า {MIN_FREE_GB:g} GB"


def write_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False))
    tmp.replace(path)


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def find_ffmpeg():
    found = shutil.which("ffmpeg") or next(
        map(str, Path(os.environ.get("REC_VENV", HOME / "venv")).expanduser().glob("lib/*/site-packages/imageio_ffmpeg/binaries/ffmpeg*")), None)
    return found or sys.exit("ไม่พบ ffmpeg")


def camera_url():
    if not ENV_FILE:
        sys.exit("ยังไม่ได้ตั้ง REC_ENV_FILE")
    for line in Path(ENV_FILE).expanduser().read_text().splitlines():
        if line.startswith("CAMERA_RTSP_URL="):
            return line.split("=", 1)[1].strip().strip("\"'")
    sys.exit("ไม่พบ CAMERA_RTSP_URL")


def service_active():
    return subprocess.run(["systemctl", "--user", "is-active", "--quiet", UNIT]).returncode == 0


def check_source(src):
    if not src and not CAMERA_OK.exists():
        sys.exit("ยังไม่ได้อนุญาตให้ใช้กล้องจริง: เจ้าของบ้านตกลงแล้วค่อยสั่ง rec allow-camera")


def finish(result):
    write_json(STATE, {"result": result, "at": time.strftime("%F %T")})
    JOB.unlink(missing_ok=True)
    print(result, flush=True)


def pump_log(pipe):
    for line in pipe:  # ห้ามให้รหัสใน URL หลุดลง log
        if "Non-monotonic DTS" in line:  # กล้องส่งเวลาซ้ำทุก 2 วินาที ffmpeg เลื่อนให้ 1 ms ไม่มีผลกับภาพ
            continue
        print("ffmpeg:", re.sub(r"//[^/@\s]+@", "//***@", line.rstrip()), flush=True)


def record_once(src, label, deadline):
    """อัดหนึ่งรอบ คืนข้อความถ้าต้องจบงาน คืน None ถ้าสตรีมหลุดและควรต่อใหม่"""
    out = DATA / label / time.strftime("%F")
    out.mkdir(parents=True, exist_ok=True)
    source = (["-re", "-stream_loop", "-1", "-i", src] if src else
              ["-rtsp_transport", "tcp", "-timeout", "15000000", "-i", camera_url()])
    proc = subprocess.Popen(
        [find_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "warning", *source,
         "-map", "0:v:0", "-an", "-c", "copy", "-f", "segment", "-segment_time", str(SEGMENT_SEC),
         "-segment_format", "matroska", "-reset_timestamps", "1", "-strftime", "1",
         str(out / f"{label}_%Y%m%d-%H%M%S.mkv")],
        stderr=subprocess.PIPE, text=True, errors="replace")
    threading.Thread(target=pump_log, args=(proc.stderr,), daemon=True).start()
    last_size, last_growth = used_bytes(), time.monotonic()
    try:
        while True:
            if stopping.wait(2):
                return "หยุดตามคำสั่ง"
            if time.time() >= deadline:
                return "อัดครบเวลา"
            if reason := over_limit():
                return "หยุดเอง: " + reason
            if proc.poll() is not None:
                return None
            size = used_bytes()
            if size > last_size:
                last_size, last_growth = size, time.monotonic()
            elif time.monotonic() - last_growth > STALL_SEC:
                print("ไม่มีข้อมูลใหม่ ต่อใหม่", flush=True)
                return None
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)  # ให้ ffmpeg ปิดไฟล์ให้เรียบร้อย
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def run():
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.set())
    job = read_json(JOB)
    if not job:
        return print("ไม่มีงาน ใช้ rec start <ชื่อ> <นาที>")  # จบปกติ systemd จะได้ไม่วนเปิดใหม่
    if not job.get("src") and not CAMERA_OK.exists():
        return finish("ไม่เริ่มอัด: ยังไม่ได้อนุญาตให้ใช้กล้องจริง")
    if reason := over_limit():
        return finish("ไม่เริ่มอัด: " + reason)
    print(f"เริ่มอัด {job['label']}", flush=True)
    while True:
        if result := record_once(job.get("src"), job["label"], job["until"]):
            return finish(result)
        print("สตรีมหลุด ลองใหม่ใน 5 วินาที", flush=True)
        if stopping.wait(5):
            return finish("หยุดตามคำสั่ง")


def start(label, minutes, src):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", label):
        sys.exit("ชื่อใช้ได้แค่ a-z 0-9 _ - เช่น climb")
    if not 0 < minutes <= MAX_MINUTES:
        sys.exit(f"นาทีต้องอยู่ระหว่าง 0 ถึง {MAX_MINUTES}")
    src = str(Path(src).resolve(strict=True)) if src else None
    check_source(src)
    if service_active():
        sys.exit("กำลังอัดอยู่ สั่ง rec stop ก่อน")
    if reason := over_limit():
        sys.exit("ไม่เริ่มอัด: " + reason)
    write_json(JOB, {"label": label, "until": time.time() + minutes * 60, "src": src})
    subprocess.run(["systemctl", "--user", "start", UNIT], check=True)
    print(f"เริ่มอัด {label} นาน {minutes:g} นาที")


def status():
    job = read_json(JOB)
    if service_active() and job:
        print(f"กำลังอัด: {job['label']} เหลือ {max(0, job['until'] - time.time()) / 60:.1f} นาที")
    else:
        last = read_json(STATE)
        print("ไม่ได้อัด", f"(ล่าสุด {last['at']}: {last['result']})" if last else "")
    print(f"ใช้ไป {used_bytes() / 1e9:.2f} / {MAX_GB:g} GB · ดิสก์เครื่องเหลือ {shutil.disk_usage(DATA).free / 1e9:.0f} GB")
    print("กล้องจริง:", "อนุญาตแล้ว" if CAMERA_OK.exists() else "ยังไม่อนุญาต")


def main():
    os.umask(0o077)  # วิดีโอคนในบ้าน ให้บัญชีนี้อ่านได้บัญชีเดียว
    DATA.mkdir(parents=True, exist_ok=True)
    parser = argparse.ArgumentParser(prog="rec", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("run", "stop", "status", "allow-camera", "deny-camera"):
        sub.add_parser(name)
    p = sub.add_parser("start")
    p.add_argument("label")
    p.add_argument("minutes", type=float)
    p.add_argument("--src", help="ไฟล์วิดีโอจำลองสำหรับทดสอบ แทนกล้องจริง")
    a = parser.parse_args()
    if a.cmd == "run":
        run()
    elif a.cmd == "start":
        start(a.label, a.minutes, a.src)
    elif a.cmd == "status":
        status()
    else:
        if a.cmd == "allow-camera":
            CAMERA_OK.touch()
        else:
            if a.cmd == "deny-camera":
                CAMERA_OK.unlink(missing_ok=True)
            subprocess.run(["systemctl", "--user", "stop", UNIT], check=True)
        status()


if __name__ == "__main__":
    main()
