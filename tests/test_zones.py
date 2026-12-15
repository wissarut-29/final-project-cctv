"""เทสต์แนวรั้วและพื้นที่จากแดชบอร์ด (src/zones.py) ไม่ต้องใช้ GPU กล้อง หรือ Ollama

    python -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from live import live_behavior, rule_certain  # noqa: E402
from pipeline import Track  # noqa: E402
from zones import (ZoneSet, ZoneSource, cross, fence_side, foot_of, load_file,  # noqa: E402
                   point_in_polygon)

W, H = 1600, 900


def fence(direction="in", pts=((0.1, 0.5), (0.9, 0.5)), modes=("home", "away"), zid=1):
    return {"id": zid, "name": "รั้วหน้าบ้าน", "kind": "fence_line", "points": [list(p) for p in pts],
            "direction": direction, "active_modes": list(modes), "enabled": True}


def watch(dwell=None, modes=("away",), zid=2):
    return {"id": zid, "name": "หน้าประตู", "kind": "watch",
            "points": [[0.4, 0.4], [0.6, 0.4], [0.6, 0.8], [0.4, 0.8]],
            "dwell_sec": dwell, "active_modes": list(modes), "enabled": True}


def box_at(fx, fy, h=200):
    """กรอบคนที่เท้าอยู่ที่ (fx, fy) พิกัด 0..1"""
    x, y = fx * W, fy * H
    return [x - 40, y - h, x + 40, y]


def walk(zs, tr, ys, x=0.5, t0=0.0, dt=0.1, mode="away"):
    t = t0
    for y in ys:
        b = box_at(x, y)
        tr.last_t = t
        zs.update(tr, b, t, mode, W, H)
        t += dt
    return t


class GeometryTest(unittest.TestCase):
    def test_foot_is_bottom_center(self):
        self.assertEqual(foot_of([10, 20, 30, 100]), (20, 100))

    def test_point_in_polygon(self):
        sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
        self.assertTrue(point_in_polygon((5, 5), sq))
        self.assertFalse(point_in_polygon((15, 5), sq))
        self.assertFalse(point_in_polygon((5, -1), sq))

    def test_in_side_matches_dashboard_arrow(self):
        """ZonesTab.tsx: ด้านในบ้าน = ด้านขวาของทิศที่วาด (normal = (-dy, dx), แกน y ชี้ลง)
        เส้นที่วาดจากซ้ายไปขวา -> ด้านในบ้านคือด้านล่างของภาพ"""
        a, b = (0, 450), (1600, 450)
        self.assertGreater(cross(a, b, (800, 800)), 0)
        self.assertLess(cross(a, b, (800, 100)), 0)
        # วาดกลับทิศ (ปุ่ม "สลับด้าน") ด้านในบ้านต้องสลับด้วย
        self.assertLess(cross(b, a, (800, 800)), 0)

    def test_side_needs_foot_within_segment(self):
        line = [(100, 450), (500, 450)]
        self.assertEqual(fence_side(line, (300, 600), 5), 1)
        self.assertEqual(fence_side(line, (300, 300), 5), -1)
        self.assertEqual(fence_side(line, (900, 600), 5), 0)    # นอกช่วงความยาวของเส้น
        self.assertEqual(fence_side(line, (300, 452), 5), 0)    # ใกล้เส้นเกินไป

    def test_polyline_uses_each_segment(self):
        line = [(0, 400), (800, 400), (800, 0)]     # รั้วหักมุม
        self.assertEqual(fence_side(line, (400, 600), 5), 1)
        self.assertEqual(fence_side(line, (700, 200), 5), -1)   # ใกล้ส่วนที่สอง: ซ้ายของทิศลงขึ้นบน = นอก


class FenceCrossTest(unittest.TestCase):
    def test_crossing_inward_sets_fence_climbing(self):
        zs = ZoneSet([fence("in")])
        tr = Track(1, 0.0)
        walk(zs, tr, [0.3, 0.32, 0.35, 0.4, 0.45, 0.55, 0.6, 0.65])
        self.assertTrue(tr.crossed)
        self.assertEqual(tr.rule_behavior(H), "fence_climbing")
        # ให้ VLM ยืนยันก่อน (ผู้ใช้เลือก) -> ไม่ใช่ผลที่แน่ชัด
        self.assertFalse(rule_certain(tr, H))

    def test_walking_outward_is_not_intrusion(self):
        zs = ZoneSet([fence("in")])
        tr = Track(1, 0.0)
        walk(zs, tr, [0.7, 0.65, 0.6, 0.55, 0.45, 0.4, 0.35])
        self.assertFalse(tr.crossed)

    def test_out_and_both(self):
        for direction, ys, expect in (("out", [0.7, 0.65, 0.6, 0.4, 0.35, 0.3], True),
                                      ("out", [0.3, 0.35, 0.4, 0.6, 0.65, 0.7], False),
                                      ("both", [0.7, 0.65, 0.6, 0.4, 0.35, 0.3], True),
                                      ("both", [0.3, 0.35, 0.4, 0.6, 0.65, 0.7], True)):
            zs = ZoneSet([fence(direction)])
            tr = Track(1, 0.0)
            walk(zs, tr, ys)
            self.assertEqual(tr.crossed, expect, (direction, ys))

    def test_first_seen_inside_is_not_crossing(self):
        zs = ZoneSet([fence("in")])
        tr = Track(1, 0.0)
        walk(zs, tr, [0.7, 0.72, 0.75, 0.7])
        self.assertFalse(tr.crossed)

    def test_jitter_on_line_is_ignored(self):
        """กรอบสั่นข้ามเส้นไปมาเฟรมเดียว ไม่นับว่าข้าม"""
        zs = ZoneSet([fence("in")])
        tr = Track(1, 0.0)
        walk(zs, tr, [0.45, 0.45, 0.45, 0.52, 0.45, 0.52, 0.45, 0.45])
        self.assertFalse(tr.crossed)

    def test_beside_the_fence_end_is_not_crossing(self):
        zs = ZoneSet([fence("in", pts=((0.1, 0.5), (0.4, 0.5)))])
        tr = Track(1, 0.0)
        walk(zs, tr, [0.3, 0.35, 0.4, 0.6, 0.65, 0.7], x=0.8)
        self.assertFalse(tr.crossed)

    def test_inactive_mode_and_disabled(self):
        zs = ZoneSet([fence("in", modes=("away",))])
        tr = Track(1, 0.0)
        walk(zs, tr, [0.3, 0.35, 0.4, 0.6, 0.65, 0.7], mode="home")
        self.assertFalse(tr.crossed)
        d = fence("in")
        d["enabled"] = False
        tr = Track(1, 0.0)
        walk(ZoneSet([d]), tr, [0.3, 0.35, 0.4, 0.6, 0.65, 0.7])
        self.assertFalse(tr.crossed)

    def test_ignore_zone_outside_fence_does_not_hide_crossing(self):
        """พื้นที่ยกเว้นคลุมทางเท้าชิดรั้วด้านนอก: คนที่เดินจากทางเท้าเข้าบ้านต้องนับว่าข้าม
        (live.py ส่งทุกคนเข้า update ก่อน แล้วค่อยตัดคนในพื้นที่ยกเว้น)"""
        ign = {"id": 9, "name": "ทางเท้า", "kind": "ignore", "points": [[0, 0], [1, 0], [1, 0.49], [0, 0.49]]}
        zs = ZoneSet([fence("in"), ign])
        tr = Track(1, 0.0)
        ys = [0.3, 0.35, 0.4, 0.45, 0.55, 0.6, 0.65]
        self.assertTrue(zs.ignored(box_at(0.5, 0.3), "away", W, H))
        walk(zs, tr, ys)
        self.assertTrue(tr.crossed)
        self.assertFalse(zs.ignored(box_at(0.5, 0.65), "away", W, H))

    def test_vlm_gets_crossed_fence(self):
        zs = ZoneSet([fence("in", zid=1), fence("in", pts=((0.1, 0.2), (0.9, 0.2)), zid=5)])
        tr = Track(1, 0.0)
        walk(zs, tr, [0.1, 0.12, 0.15, 0.25, 0.3, 0.32])
        self.assertEqual(tr.cross_id, 5)
        self.assertEqual(zs.vlm_fence("away", W, H, tr.cross_id), [(160.0, 180.0), (1440.0, 180.0)])
        self.assertEqual(zs.vlm_fence("away", W, H), [(160.0, 450.0), (1440.0, 450.0)])

    def test_vlm_gets_fence_in_pixels(self):
        zs = ZoneSet([fence("in")])
        self.assertEqual(zs.vlm_fence("away", W, H), [(160.0, 450.0), (1440.0, 450.0)])
        self.assertIsNone(ZoneSet().vlm_fence("away", W, H))


class WatchZoneTest(unittest.TestCase):
    def test_dwell_counts_only_time_inside(self):
        zs = ZoneSet([watch(dwell=10)])
        tr = Track(1, 0.0)
        t = walk(zs, tr, [0.2] * 150)               # 15 วินาทีนอกพื้นที่
        self.assertEqual(tr.zone_time, 0.0)
        self.assertEqual(tr.zone_limit, 10.0)
        self.assertEqual(tr.rule_behavior(H), "passing")   # อยู่ในภาพ 15 วินาที แต่ไม่ได้อยู่ในพื้นที่
        walk(zs, tr, [0.6] * 90, t0=t)               # 9 วินาทีในพื้นที่
        self.assertAlmostEqual(tr.zone_time, 9.0, delta=0.15)
        self.assertNotEqual(tr.rule_behavior(H), "loitering")
        walk(zs, tr, [0.6] * 20, t0=t + 9.0)
        self.assertGreater(tr.zone_time, 10.0)
        self.assertEqual(tr.rule_behavior(H), "loitering")
        self.assertTrue(rule_certain(tr, H))
        self.assertEqual(live_behavior(tr, H), ("loitering", "rule"))

    def test_default_dwell_from_dashboard(self):
        zs = ZoneSet([watch()], dwell_default=45)
        tr = Track(1, 0.0)
        walk(zs, tr, [0.6] * 3)
        self.assertEqual(tr.zone_limit, 45.0)

    def test_gap_is_capped(self):
        """track หายไปนาน (เช่น กล้องหลุด) ไม่นับช่วงที่ไม่เห็นเป็นเวลาในพื้นที่"""
        zs = ZoneSet([watch(dwell=10)])
        tr = Track(1, 0.0)
        zs.update(tr, box_at(0.5, 0.6), 0.0, "away", W, H)
        zs.update(tr, box_at(0.5, 0.6), 30.0, "away", W, H)
        self.assertLessEqual(tr.zone_time, 1.0)

    def test_no_watch_zone_keeps_old_rule(self):
        """กล้องไม่มีพื้นที่เฝ้าระวังเลย -> เกณฑ์เดิม 20 วินาทีที่อยู่ในภาพ"""
        zs = ZoneSet([fence()])
        tr = Track(1, 0.0)
        walk(zs, tr, [0.7] * 250)
        self.assertIsNone(tr.zone_limit)
        self.assertEqual(tr.rule_behavior(H), "loitering")

    def test_watch_zone_off_in_this_mode(self):
        """มีพื้นที่เฝ้าระวัง แต่ไม่ได้ตั้งให้ทำงานในโหมดอยู่บ้าน -> ไม่ตัดสินเดินวนเวียนจากเวลา"""
        zs = ZoneSet([watch(dwell=10, modes=("away",))])
        tr = Track(1, 0.0)
        walk(zs, tr, [0.6] * 250, mode="home")
        self.assertEqual(tr.zone_limit, float("inf"))
        self.assertEqual(tr.rule_behavior(H), "passing")

    def test_experiment_track_unchanged(self):
        """Track ที่ไม่ได้ผ่าน zones (การทดลองบทที่ 4) ใช้กฎเดิม"""
        tr = Track(1, 0.0)
        tr.last_t = 19.0
        self.assertEqual(tr.rule_behavior(H), "passing")
        tr.last_t = 21.0
        self.assertEqual(tr.rule_behavior(H), "loitering")


class IgnoreAndPrivacyTest(unittest.TestCase):
    def test_ignore_zone(self):
        zs = ZoneSet([{"id": 3, "name": "ทางเท้า", "kind": "ignore", "points": [[0, 0.8], [1, 0.8], [1, 1], [0, 1]]}])
        self.assertTrue(zs.ignored(box_at(0.5, 0.9), "away", W, H))
        self.assertFalse(zs.ignored(box_at(0.5, 0.5), "away", W, H))

    def test_privacy_mask_blackens_copy(self):
        zs = ZoneSet([{"id": 4, "name": "บ้านข้าง", "kind": "privacy_mask",
                       "points": [[0, 0], [0.5, 0], [0.5, 0.5], [0, 0.5]]}])
        frame = np.full((H, W, 3), 200, np.uint8)
        out = zs.mask_privacy(frame, "away")
        self.assertEqual(int(out[100, 100].max()), 0)
        self.assertEqual(int(out[800, 1500].min()), 200)
        self.assertEqual(int(frame[100, 100].min()), 200)      # ภาพเดิมไม่ถูกแก้
        self.assertIs(ZoneSet().mask_privacy(frame, "away"), frame)

    def test_invalid_zones_dropped(self):
        zs = ZoneSet([{"kind": "watch", "points": [[0, 0], [1, 1]]}, {"kind": "xxx", "points": [[0, 0], [1, 1], [0, 1]]}])
        self.assertFalse(zs)


class ConfigTest(unittest.TestCase):
    CFG = {"version": 7, "detection": {"dwell_sec_default": 30},
           "cameras": [{"key": "front", "zones": [fence(), watch()]}, {"key": "side", "zones": []}]}

    def test_from_config_picks_camera(self):
        zs = ZoneSet.from_config(self.CFG, "FRONT")
        self.assertEqual(len(zs.zones), 2)
        self.assertEqual(zs.dwell_default, 30)
        self.assertEqual(zs.version, 7)
        self.assertFalse(ZoneSet.from_config(self.CFG, "nope"))

    def test_load_file_formats(self):
        with tempfile.TemporaryDirectory() as d:
            for data, n in ((self.CFG, 2), ({"zones": [watch()]}, 1), ([fence()], 1)):
                p = Path(d) / "z.json"
                p.write_text(json.dumps(data), encoding="utf-8")
                self.assertEqual(len(load_file(str(p), "front").zones), n)

    def test_source_polls_backend_with_api_key(self):
        seen = []
        cfg = dict(self.CFG)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                seen.append((self.path, self.headers.get("X-Api-Key")))
                body = json.dumps(cfg).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            logs = []
            src = ZoneSource(f"http://127.0.0.1:{srv.server_port}", "k123", "front", log=logs.append)
            self.assertTrue(src.poll())
            self.assertEqual(seen[0], ("/internal/config", "k123"))
            self.assertEqual(len(src.zones.zones), 2)
            self.assertFalse(src.poll())                 # version เดิม ไม่โหลดซ้ำ
            cfg["version"] = 8
            cfg["cameras"] = [{"key": "front", "zones": []}]
            self.assertTrue(src.poll())
            self.assertFalse(src.zones)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_source_keeps_last_good_when_backend_down(self):
        logs = []
        src = ZoneSource("http://127.0.0.1:9", "k", "front", log=logs.append)
        src.zones = ZoneSet([fence()], version=3)
        self.assertFalse(src.poll())
        self.assertFalse(src.poll())
        self.assertEqual(len(src.zones.zones), 1)
        self.assertEqual(len(logs), 1)                  # แจ้งครั้งเดียว ไม่ท่วม log


if __name__ == "__main__":
    unittest.main()
