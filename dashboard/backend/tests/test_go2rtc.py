"""go2rtc + ค้นหากล้อง ONVIF: ค้นหาแบบ unicast, ต่อกล้อง (PIN, ไม่เก็บรหัส, ไม่ทับสตรีมเดิมเมื่อต่อไม่ได้), ส่งต่อภาพเฉพาะสตรีมที่ตั้งไว้"""
import socket
import threading

import pytest

from test_core import c  # noqa: F401  ใช้ fixture เดียวกัน (DB ทดสอบ)
from app import go2rtc as g2
from app.config import settings

MATCH = ('<?xml version="1.0"?><e:Envelope xmlns:e="x" xmlns:d="y"><e:Body><d:ProbeMatches><d:ProbeMatch>'
         '<d:Scopes>onvif://www.onvif.org/name/C320WS onvif://www.onvif.org/hardware/C320WS onvif://www.onvif.org/location/Hong%20Kong</d:Scopes>'
         '<d:XAddrs>http://{ip}:2020/onvif/device_service</d:XAddrs></d:ProbeMatch></d:ProbeMatches></e:Body></e:Envelope>')


def test_parse_probe_match_and_fault():
    m = g2.parse_probe_match("192.168.1.20", MATCH.format(ip="192.168.1.20").encode())
    assert m == {"ip": "192.168.1.20", "xaddr": "http://192.168.1.20:2020/onvif/device_service", "name": "C320WS", "hardware": "C320WS"}
    assert g2.parse_probe_match("192.168.1.9", b"<Envelope><Body><Fault>InvalidArgVal</Fault></Body></Envelope>") is None


def test_scan_unicast_finds_responder(monkeypatch):
    """ตอบเฉพาะ Probe ที่ส่งตรงมา (เหมือนกล้องหลัง ufw) → ต้องเจอ"""
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    srv.bind(("127.0.0.1", 0))
    srv.settimeout(3)
    monkeypatch.setattr(g2, "WSD_PORT", srv.getsockname()[1])
    got = []

    def serve():
        try:
            while True:
                data, addr = srv.recvfrom(65535)
                got.append(data)
                if b"NetworkVideoTransmitter" in data:
                    srv.sendto(MATCH.format(ip="127.0.0.1").encode(), addr)
        except OSError:
            pass

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    import ipaddress
    items = g2.scan(ipaddress.ip_network("127.0.0.0/30"), wait=0.5)
    srv.close()
    assert [i["ip"] for i in items] == ["127.0.0.1"] and items[0]["name"] == "C320WS"
    with pytest.raises(g2.CameraError):
        g2.scan(ipaddress.ip_network("10.0.0.0/16"))


def test_url_builders_reject_outside_lan():
    assert g2.rtsp_with_auth("rtsp://192.168.1.20:554/stream1", "camuser", "p@ss:w/rd") == "rtsp://camuser:p%40ss%3Aw%2Frd@192.168.1.20:554/stream1"
    assert g2.manual_uri("192.168.1.20", 554, "/stream2") == "rtsp://192.168.1.20:554/stream2"
    for bad in ("8.8.8.8", "127.0.0.1", "example.com"):
        with pytest.raises(g2.CameraError):
            g2.manual_uri(bad, 554, "stream1")
    with pytest.raises(g2.CameraError):
        g2.manual_uri("192.168.1.5", 554, "../x")
    with pytest.raises(g2.CameraError):
        g2.rtsp_with_auth("rtsp://1.2.3.4/s", "a", "b")


class FakeG2:
    """แทน go2rtc: เก็บสตรีมในหน่วยความจำ · ภาพได้เฉพาะ URL ที่มีรหัสถูก"""
    def __init__(self, good_pw="right"):
        self.s, self.good = {}, good_pw

    async def streams(self):
        return {k: {"online": True, "host": v.split("@")[-1].split(":")[0].split("/")[0]} for k, v in self.s.items()}

    async def put_stream(self, name, src):
        self.s[name] = src

    async def delete_stream(self, name):
        self.s.pop(name, None)

    async def frame(self, name, timeout=12):
        if f":{self.good}@" not in self.s.get(name, ""):
            raise g2.CameraError("ต่อกล้องไม่ได้")
        return b"jpg"


@pytest.fixture()
def fake(monkeypatch):
    f = FakeG2()
    monkeypatch.setattr(settings, "go2rtc_url", "http://g2.test")
    for n in ("streams", "put_stream", "delete_stream", "frame"):
        monkeypatch.setattr(g2, n, getattr(f, n))

    async def info(xaddr, user, pw):
        if pw != f.good:
            raise g2.CameraError("ชื่อผู้ใช้หรือรหัสผ่านกล้องไม่ถูกต้อง")
        return {"manufacturer": "tp-link", "model": "Tapo C320WS",
                "streams": [{"profile": "profile_1", "uri": "rtsp://192.168.1.20:554/stream1"},
                            {"profile": "profile_2", "uri": "rtsp://192.168.1.20:554/stream2"}]}
    monkeypatch.setattr(g2, "onvif_info", info)

    async def disc():
        return {"subnet": "192.168.1.0/24", "took_ms": 1, "items": [{"ip": "192.168.1.20", "xaddr": "http://192.168.1.20:2020/onvif/device_service", "name": "C320WS", "hardware": "C320WS"}]}
    monkeypatch.setattr(g2, "discover", disc)
    return f


def test_go2rtc_off_is_clear_error(c, monkeypatch):
    monkeypatch.setattr(settings, "go2rtc_url", "")
    assert c.get("/api/v1/go2rtc/status").json() == {"configured": False, "streams": []}
    assert c.post("/api/v1/cameras/discover").status_code == 503


def test_connect_onvif_new_camera_keeps_password_out(c, fake):
    d = c.post("/api/v1/cameras/discover").json()
    assert d["items"][0]["ip"] == "192.168.1.20" and d["items"][0]["used_by"] is None
    body = {"method": "onvif", "name": "Garage", "ip": "192.168.1.20", "xaddr": d["items"][0]["xaddr"], "profile": 1,
            "username": "camuser", "password": "right"}
    assert c.post("/api/v1/cameras/connect", json=body).status_code == 403          # ต้องใส่ PIN
    bad = c.post("/api/v1/cameras/connect", json={**body, "password": "wrong", "pin": "246810"})
    assert bad.status_code == 422 and "รหัสผ่าน" in bad.json()["error"]["message"]
    n_before = len(c.get("/api/v1/config").json()["cameras"])
    r = c.post("/api/v1/cameras/connect", json={**body, "pin": "246810"})
    assert r.status_code == 200, r.text
    cam = r.json()
    assert cam["source_type"] == "go2rtc" and cam["source_ref"] == cam["key"] and cam["model"] == "Tapo C320WS"
    assert fake.s == {cam["key"]: "rtsp://camuser:right@192.168.1.20:554/stream2"}  # ชั่วคราวถูกลบ · เลือกสตรีมที่ 2
    cfg = c.get("/api/v1/config")
    assert len(cfg.json()["cameras"]) == n_before + 1 and "right" not in cfg.text
    audit = c.get("/api/v1/audit").text
    assert "camera.connect" in audit and "right" not in audit
    used = c.post("/api/v1/cameras/discover").json()["items"][0]["used_by"]
    assert used == {"camera_id": cam["id"], "name": "Garage"}
    # ลบกล้อง → ลบสตรีมที่แดชบอร์ดสร้างใน go2rtc ด้วย
    assert c.request("DELETE", f"/api/v1/cameras/{cam['id']}", json={"pin": "246810"}).status_code == 200
    assert fake.s == {}


def test_failed_connect_does_not_replace_working_stream(c, fake):
    front = next(x for x in c.get("/api/v1/config").json()["cameras"] if x["key"] == "front")
    ok = {"method": "manual", "camera_id": front["id"], "ip": "192.168.1.20", "path": "stream1",
          "username": "camuser", "password": "right", "pin": "246810"}
    r = c.post("/api/v1/cameras/connect", json=ok)
    assert r.status_code == 200 and r.json()["id"] == front["id"] and r.json()["source_ref"] == "front"
    r = c.post("/api/v1/cameras/connect", json={**ok, "password": "wrong"})
    assert r.status_code == 422
    assert fake.s == {"front": "rtsp://camuser:right@192.168.1.20:554/stream1"}
    assert c.post("/api/v1/cameras/connect", json={**ok, "ip": "8.8.8.8"}).status_code == 422
    assert c.post("/api/v1/cameras/connect", json={"method": "manual", "ip": "192.168.1.20", "name": "", "pin": "246810"}).status_code == 422


def test_proxy_only_configured_streams(c, fake, monkeypatch):
    calls = []

    class Resp:
        status_code, content, headers = 200, b"#EXTM3U", {"content-type": "application/vnd.apple.mpegurl"}

    class Cl:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, path, params=None):
            calls.append((path, params))
            return Resp()

    monkeypatch.setattr(g2, "_client", lambda timeout=10: Cl())
    front = next(x for x in c.get("/api/v1/config").json()["cameras"] if x["key"] == "front")
    c.post("/api/v1/cameras/connect", json={"method": "manual", "camera_id": front["id"], "ip": "192.168.1.20",
                                           "username": "u", "password": "right", "pin": "246810"})
    r = c.get("/api/v1/go2rtc/stream.m3u8?src=front&extra=1")
    assert r.status_code == 200 and r.text == "#EXTM3U" and calls[-1] == ("/api/stream.m3u8", {"src": "front"})
    assert c.get("/api/v1/go2rtc/hls/segment.ts?id=abc").status_code == 200
    assert c.get("/api/v1/go2rtc/stream.m3u8?src=other").status_code == 404     # ไม่ใช่สตรีมของกล้องที่ตั้งไว้
    assert c.get("/api/v1/go2rtc/streams").status_code == 404                   # API อื่นของ go2rtc ห้าม (มีรหัสกล้อง)
    assert c.get("/api/v1/go2rtc/config").status_code == 404


def test_mp4_stream_proxy(c, fake, monkeypatch):
    class R:
        status_code = 200
        async def aiter_raw(self):
            for b in (b"ftyp", b"moof", b"mdat"):
                yield b
        async def aclose(self):
            closed.append("r")

    class Cl:
        def build_request(self, m, path, params=None):
            sent.append((path, params))
        async def send(self, req, stream=False):
            return R()
        async def aclose(self):
            closed.append("c")

    sent, closed = [], []
    monkeypatch.setattr(g2, "_client", lambda timeout=10: Cl())
    front = next(x for x in c.get("/api/v1/config").json()["cameras"] if x["key"] == "front")
    c.post("/api/v1/cameras/connect", json={"method": "manual", "camera_id": front["id"], "ip": "192.168.1.20",
                                           "username": "u", "password": "right", "pin": "246810"})
    r = c.get("/api/v1/go2rtc/stream.mp4?src=front")
    assert r.status_code == 200 and r.content == b"ftypmoofmdat" and r.headers["content-type"] == "video/mp4"
    assert sent[-1] == ("/api/stream.mp4", {"src": "front"}) and closed == ["r", "c"]
    assert c.get("/api/v1/go2rtc/stream.mp4?src=side").status_code == 404
