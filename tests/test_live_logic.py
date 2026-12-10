"""เทสต์ตรรกะยืนยันเหตุการณ์และการตรวจกล้องถูกบังของโหมดรันสด (src/live.py) ไม่ต้องใช้ GPU กล้อง หรือ Ollama

    python -m unittest discover -s tests -v
"""
import sys
import time
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from live import (AlertState, LiveView, TamperDetector, mask_url, parse_addr, parse_points,  # noqa: E402
                  update_key, vlm_bump_for)  # noqa: E402
from pipeline import Track  # noqa: E402
from vlm_client import BehaviorResult  # noqa: E402

H = 480


def track_with(vlm=None, objs=()):
    tr = Track(1, 0.0)
    tr.objs = set(objs)
    tr.vlm = vlm
    return tr


class AlertStateTest(unittest.TestCase):
    def test_needs_three_consecutive_frames(self):
        a = AlertState(3, 10, 60)
        self.assertIsNone(a.step("suspicious", 0.0))
        self.assertIsNone(a.step("suspicious", 0.1))
        self.assertEqual(a.step("suspicious", 0.2), "start")
        self.assertEqual(a.level, "suspicious")

    def test_normal_frame_resets_count(self):
        a = AlertState(3, 10, 60)
        a.step("suspicious", 0.0)
        a.step("suspicious", 0.1)
        self.assertIsNone(a.step("normal", 0.2))
        self.assertIsNone(a.step("suspicious", 0.3))
        self.assertIsNone(a.step("suspicious", 0.4))
        self.assertEqual(a.step("suspicious", 0.5), "start")

    def test_confirmed_skips_wait(self):
        a = AlertState(3, 10, 60)
        self.assertEqual(a.step("intruder", 0.0, confirmed=True), "start")
        self.assertEqual(a.level, "intruder")

    def test_clear_after_quiet(self):
        a = AlertState(3, 10, 60)
        a.step("suspicious", 0.0, confirmed=True)
        self.assertIsNone(a.step("normal", 5.0))
        self.assertEqual(a.step("normal", 10.0), "clear")
        self.assertEqual(a.level, "normal")

    def test_downgrade_to_recent_level_not_clear(self):
        a = AlertState(3, 10, 60)
        a.step("intruder", 0.0, confirmed=True)
        a.step("suspicious", 5.0)
        self.assertEqual(a.step("normal", 10.0), "update")
        self.assertEqual(a.level, "suspicious")

    def test_repeat_every_60s(self):
        a = AlertState(3, 10, 60)
        a.step("intruder", 0.0, confirmed=True)
        self.assertIsNone(a.step("intruder", 30.0))
        self.assertEqual(a.step("intruder", 60.0), "update")
        self.assertIsNone(a.step("intruder", 61.0))


class UpdateKeyTest(unittest.TestCase):
    """ส่ง update ซ้ำเมื่อ VLM ยืนยันหรือสลับโหมด ไม่ใช่เมื่อผลจากกฎแกว่ง"""

    def test_rule_results_do_not_change_key(self):
        self.assertEqual(update_key(("loitering", "rule"), "away"), update_key(("face_covered", "rule"), "away"))
        self.assertEqual(update_key(None, "away"), update_key(("loitering", "rule"), "away"))

    def test_vlm_confirm_and_mode_change_key(self):
        rule = update_key(("loitering", "rule"), "away")
        self.assertNotEqual(update_key(("loitering", "VLM"), "away"), rule)
        self.assertNotEqual(update_key(("loitering", "rule"), "home"), rule)


class TamperDetectorTest(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(0)
        blocks = rng.integers(40, 216, (9, 16, 3), np.uint8)
        self.scene = np.repeat(np.repeat(blocks, 40, 0), 40, 1)
        self.covered = np.full_like(self.scene, 15)

    def run_for(self, d, frame, t0, seconds):
        for i in range(int(seconds * 10) + 1):
            d.step(frame, t0 + i / 10)
        return d.blocked

    def test_cover_then_recover(self):
        d = TamperDetector(hold_s=5, recover_s=3)
        self.assertFalse(self.run_for(d, self.scene, 0, 10))
        self.assertFalse(self.run_for(d, self.covered, 10.1, 4))    # ยังไม่ครบ 5 วินาที
        self.assertTrue(self.run_for(d, self.covered, 14.2, 2))
        self.assertFalse(self.run_for(d, self.scene, 16.3, 4))

    def test_brief_pass_is_ignored(self):
        d = TamperDetector(hold_s=5)
        self.run_for(d, self.scene, 0, 5)
        self.run_for(d, self.covered, 5.1, 2)
        self.assertFalse(self.run_for(d, self.scene, 7.2, 1))
        self.assertFalse(self.run_for(d, self.covered, 8.3, 4))     # ตัวจับเวลาเริ่มนับใหม่

    def test_lighting_change_is_not_blocked(self):
        d = TamperDetector(hold_s=5)
        self.run_for(d, self.scene, 0, 5)
        self.assertFalse(self.run_for(d, (self.scene * 0.5).astype(np.uint8), 5.1, 20))

    def test_blurred_lens_is_blocked(self):
        d = TamperDetector(hold_s=5)
        self.run_for(d, self.scene, 0, 5)
        smear = cv2.GaussianBlur(self.scene, (0, 0), 60) // 3
        self.assertTrue(self.run_for(d, smear, 5.1, 7))

    def test_covered_from_start(self):
        self.assertTrue(self.run_for(TamperDetector(hold_s=5), self.covered, 0, 6))


class VLMBumpTest(unittest.TestCase):
    """ผล VLM ที่ล้มเหลวหรือ unclear ต้องไม่ถูกนับเป็นการยืนยันของ VLM (ผลจากกฎ loitering/face_covered ห้ามอ้างว่าเป็นของ VLM)"""

    def test_error_result_gives_no_bump(self):
        tr = track_with(BehaviorResult("unclear", 0.0, "", 1.0, error="Ollama: CUDA error"), objs={"helmet"})
        self.assertEqual(tr.behavior(H), ("face_covered", "rule"))   # กฎยังให้ระดับน่าสงสัย
        self.assertIsNone(vlm_bump_for(tr, H, "normal"))

    def test_unclear_result_gives_no_bump(self):
        tr = track_with(BehaviorResult("unclear", 0.4, "dark", 1.0), objs={"masked_face"})
        self.assertIsNone(vlm_bump_for(tr, H, "normal"))

    def test_vlm_fence_climbing_bumps(self):
        tr = track_with(BehaviorResult("fence_climbing", 0.9, "climbs", 1.0))
        self.assertEqual(vlm_bump_for(tr, H, "suspicious"), (tr, "intruder", "fence_climbing"))

    def test_vlm_normal_or_lower_level_no_bump(self):
        self.assertIsNone(vlm_bump_for(track_with(BehaviorResult("passing", 0.9, "", 1.0)), H, "normal"))
        tr = track_with(BehaviorResult("loitering", 0.9, "", 1.0))
        self.assertIsNone(vlm_bump_for(tr, H, "intruder"))

    def test_keeps_higher_existing_bump(self):
        hi = track_with(BehaviorResult("fence_climbing", 0.9, "", 1.0))
        cur = vlm_bump_for(hi, H, "normal")
        lo = track_with(BehaviorResult("loitering", 0.9, "", 1.0))
        self.assertIs(vlm_bump_for(lo, H, "normal", cur), cur)


class ParsePointsTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(parse_points(" 0,420 ; 1280,380 "), [(0.0, 420.0), (1280.0, 380.0)])

    def test_empty_is_none(self):
        self.assertIsNone(parse_points(""))
        self.assertIsNone(parse_points(None))

    def test_one_point_rejected(self):
        with self.assertRaises(ValueError):
            parse_points("0,420")

    def test_bad_format_rejected(self):
        with self.assertRaises(ValueError):
            parse_points("0,420,5;1,2")
        with self.assertRaises(ValueError):
            parse_points("a,b;1,2")


class MiscTest(unittest.TestCase):
    def test_mask_url_hides_password(self):
        m = mask_url("rtsp://user:secret@10.0.0.1:554/stream1")
        self.assertTrue(m.startswith("rtsp://***@"))
        self.assertNotIn("secret", m)

    def test_rule_behavior(self):
        self.assertEqual(track_with(objs={"parcel_foodbag", "masked_face"}).rule_behavior(H), "unclear")
        self.assertEqual(track_with(objs={"parcel_foodbag"}).rule_behavior(H), "delivery")
        tr = track_with()
        tr.max_rise = 0.2 * H
        self.assertEqual(tr.rule_behavior(H), "fence_climbing")



class LiveViewTest(unittest.TestCase):
    def test_parse_addr(self):
        self.assertEqual(parse_addr("100.64.0.1:8090"), ("100.64.0.1", 8090))
        self.assertEqual(parse_addr(":8090"), ("127.0.0.1", 8090))
        for bad in ("8090", "host:", "host:abc", "host:70000"):
            with self.assertRaises(ValueError):
                parse_addr(bad)

    def test_stream_sends_jpeg_only_when_watched(self):
        import urllib.request
        view = LiveView("127.0.0.1", 0, cam="t", width=320)
        port = view.httpd.server_address[1]
        try:
            self.assertFalse(view.wants_frame())          # ไม่มีคนดู ไม่ต้องเข้ารหัสภาพ
            page = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read()
            self.assertIn(b"/stream", page)
            r = urllib.request.urlopen(f"http://127.0.0.1:{port}/stream", timeout=5)
            for _ in range(100):
                if view.wants_frame():
                    break
                time.sleep(0.01)
            self.assertTrue(view.wants_frame())
            view.push(np.zeros((480, 640, 3), np.uint8))
            self.assertEqual(r.readline().strip(), b"--frame")
            self.assertIn(b"image/jpeg", r.readline())
            n = int(r.readline().split(b":")[1])
            r.readline()
            img = cv2.imdecode(np.frombuffer(r.read(n), np.uint8), cv2.IMREAD_COLOR)
            self.assertEqual(img.shape[1], 320)            # ย่อเหลือ width ก่อนส่ง
            r.close()
        finally:
            view.close()


class FrameKeepTest(unittest.TestCase):
    """ภาพที่เก็บไว้ส่ง VLM: ย่อแล้วกรอบต้องย่อตาม ใช้ภาพร่วมกันทุกคนในเฟรม"""

    def _pipe(self, keep_side):
        from pipeline import Pipeline
        p = Pipeline.__new__(Pipeline)   # ไม่โหลด YOLO
        p.keep_side, p.frame_scale = keep_side, 1.0
        p._assoc = lambda b, objects: set()
        return p

    def test_downscale_and_box(self):
        import numpy as np
        p = self._pipe(640)
        frame = np.zeros((1440, 2560, 3), np.uint8)
        tracks = {}
        persons = [([1280, 720, 1600, 1400], "person", 0.9, 1), ([0, 0, 100, 200], "person", 0.8, 2)]
        p.observe(tracks, persons, [], frame, 0.0)
        f1, b1 = tracks[1].frames[-1]
        f2, _ = tracks[2].frames[-1]
        self.assertEqual(f1.shape, (360, 640, 3))
        self.assertEqual(b1, [320, 180, 400, 350])
        self.assertIs(f1, f2)            # คนสองคนในเฟรมเดียวกันใช้ภาพก้อนเดียว
        self.assertAlmostEqual(p.frame_scale, 0.25)

    def test_no_keep_side_keeps_full_copy(self):
        import numpy as np
        p = self._pipe(None)
        frame = np.zeros((240, 320, 3), np.uint8)
        tracks = {}
        p.observe(tracks, [([10, 10, 50, 90], "person", 0.9, 1)], [], frame, 0.0)
        f, b = tracks[1].frames[-1]
        self.assertEqual(f.shape, frame.shape)
        self.assertIsNot(f, frame)
        self.assertEqual(b, [10, 10, 50, 90])


class PurgeSnapshotsTest(unittest.TestCase):
    def test_deletes_only_old_jpg(self):
        import os
        import tempfile
        from live import purge_snapshots
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            old, new, other = d / "old.jpg", d / "new.jpg", d / "old.txt"
            for f in (old, new, other):
                f.write_bytes(b"x")
            t = 1_000_000_000
            os.utime(old, (t - 200 * 86400, t - 200 * 86400))
            os.utime(other, (t - 200 * 86400, t - 200 * 86400))
            os.utime(new, (t - 10 * 86400, t - 10 * 86400))
            self.assertEqual(purge_snapshots(d, 180, now=t), 1)
            self.assertFalse(old.exists())
            self.assertTrue(new.exists() and other.exists())
            self.assertEqual(purge_snapshots(d, 0, now=t), 0)


if __name__ == "__main__":
    unittest.main()
