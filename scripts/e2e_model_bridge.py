"""E2E: live.py (Publisher + AlertState ตัวจริง) -> Mosquitto -> model_bridge -> Backend
ไม่ใช้ YOLO/VLM: ป้อนระดับต่อเฟรมเอง แล้วสร้าง payload รูปแบบเดียวกับ live.py บรรทัด 613-621
python scripts/e2e_model_bridge.py <team-repo> <phase>   phase = run | kill
ต้องรัน Mosquitto (ACL ของ dashboard) + Backend ก่อน · รหัสใส่ทาง env ห้ามเขียนในไฟล์:
  E2E_API (http://127.0.0.1:8011/api/v1) · E2E_USER (owner) · E2E_PASSWORD · E2E_PIN (เปลี่ยนโหมด)
  E2E_MQTT_HOST (127.0.0.1) · E2E_MQTT_PORT (8283) · E2E_MQTT_USER (cctv_live) · E2E_MQTT_PASS
"""
import json, os, sys, time
from datetime import datetime

repo = sys.argv[1]
phase = sys.argv[2] if len(sys.argv) > 2 else "run"
sys.path.insert(0, os.path.join(repo, "src"))
from live import AlertState, Publisher, now_iso, update_key  # noqa: E402
from pipeline import LEVEL_TH  # noqa: E402
from vlm_client import BEHAVIOR_TH  # noqa: E402
import requests  # noqa: E402

API = os.getenv("E2E_API", "http://127.0.0.1:8011/api/v1")
s = requests.Session()
s.post(f"{API}/auth/login", json={"username": os.getenv("E2E_USER", "owner"), "password": os.environ["E2E_PASSWORD"]}).raise_for_status()


def show(tag):
    st = s.get(f"{API}/status").json()
    st = st.get("data", st)
    inc = s.get(f"{API}/incidents").json()
    inc = inc.get("data", inc)
    items = inc.get("items", inc) if isinstance(inc, dict) else inc
    print(f"\n== {tag}")
    print("status:", json.dumps({k: st.get(k) for k in ("mode", "armed_state", "state", "siren", "pending", "components", "camera_status") if k in st}, ensure_ascii=False)[:900])
    for i in (items or [])[:4]:
        print("  incident:", json.dumps({k: i.get(k) for k in ("id", "level", "behavior", "status", "source", "siren_state", "pending_siren") if k in i}, ensure_ascii=False))


pub = Publisher(os.getenv("E2E_MQTT_HOST", "127.0.0.1"), int(os.getenv("E2E_MQTT_PORT", "8283")),
                os.getenv("E2E_MQTT_USER", "cctv_live"), os.environ["E2E_MQTT_PASS"], "cctv", "tapo1", "away")
time.sleep(2)
alert = AlertState(confirm_frames=3, clear_after_s=3, repeat_s=60)


def frame(level, info=None, confirmed=False):
    st = alert.step(level, time.monotonic(), confirmed)
    if not st:
        return
    lv = alert.level
    beh, src, conf, reason, tid, objs = info if (info and st != "clear") else (("none" if st == "clear" else "unknown"), "-", 0.0, "", None, [])
    payload = {"cam": "tapo1", "event_id": f"tapo1-{alert.event_id}", "state": st, "level": lv, "level_th": LEVEL_TH[lv],
               "behavior": beh, "behavior_th": BEHAVIOR_TH.get(beh, beh), "decided_by": src, "confidence": conf,
               "reason": reason, "track_id": tid, "persons": 1, "objects": objs, "mode": pub.mode, "ts": now_iso(),
               "snapshot": "results/live/tapo1/x.jpg"}
    pub.event(payload, b"\xff\xd8fakejpeg")
    print(f"-> sent {st} {lv} {beh} ({src})")


if phase == "kill":
    # ต่อแล้วตายกะทันหัน: broker ต้องส่ง LWT offline เอง
    time.sleep(1)
    os._exit(1)

show("หลังต่อ broker (status online)")
print("โหมดที่ live.py ได้จาก backend:", pub.mode)

# 1) วนเวียน (กฎ) -> น่าสงสัย
for _ in range(3):
    frame("suspicious", ("loitering", "rule", 0.7, "ยืนนาน 60 วิ", 7, ["person"]))
time.sleep(1.5)
show("หลัง suspicious/loitering")

# 2) VLM ยืนยันปีนรั้ว -> ผู้บุกรุก (โหมด away: นับถอยหลัง 30 วิ แล้วไซเรน)
frame("intruder", ("fence_climbing", "VLM", 0.98, "คนปีนรั้ว", 7, ["person", "masked_face"]), confirmed=True)
time.sleep(1.5)
show("หลัง intruder (VLM)")
print("รอ 32 วิ ให้ครบหน่วงไซเรน ...")
time.sleep(32)
show("หลังครบ 30 วิ")

# 3) สลับโหมดจากหน้าเว็บ -> live.py ต้องได้ cctv/mode
r = s.put(f"{API}/mode", json={"mode": "home", "pin": os.environ["E2E_PIN"]})
print("PUT /mode home:", r.status_code)
time.sleep(2.5)
print("โหมดที่ live.py ได้หลังสลับ:", pub.mode)

# 4) จบเหตุการณ์
for _ in range(2):
    frame("normal"); time.sleep(2)
frame("normal")
time.sleep(1.5)
show("หลัง clear")

# 5) กล้องถูกบัง แล้วกลับมา
pub.blocked = True; pub.status("online"); time.sleep(2)
show("กล้องถูกบัง")
pub.blocked = False; pub.status("online"); time.sleep(2)
show("กล้องกลับมา")
pub.client.loop_stop(); pub.client.disconnect()
