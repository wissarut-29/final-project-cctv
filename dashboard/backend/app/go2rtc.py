"""กล้องผ่าน go2rtc + ค้นหากล้องในบ้านด้วย ONVIF (11 ธ.ค. 2569)

go2rtc เป็นตัวเดียวที่ต่อกล้อง (สเปก "go2rtc ตัวเดียว") · Backend, ตัวอัดคลิป และหน้าเว็บอ่านต่อจาก go2rtc
- go2rtc ฟังเฉพาะในเครื่อง (API 127.0.0.1:8284, RTSP 127.0.0.1:8285) มีรหัสทั้งคู่ เพราะเครื่องแม่ข่ายใช้ร่วมกับกลุ่มอื่น
- หน้าเว็บดูภาพผ่าน /api/v1/go2rtc/... (ต้องล็อกอิน) → ใช้ลิงก์เดียวกับแดชบอร์ด ไม่ต้องเปิดพอร์ตเพิ่ม
- รหัสกล้องเก็บใน go2rtc.yaml บนเครื่องแม่ข่ายเท่านั้น · ไม่เก็บในฐานข้อมูล ไม่ส่งกลับหน้าเว็บ ไม่ลง log/audit

เพิ่มกล้องได้ 3 ทาง (ผู้ใช้เลือกลำดับ 11 ธ.ค.): ค้นหาอัตโนมัติ (ONVIF) → ใส่ IP เอง → ผู้ดูแลแก้ go2rtc.yaml แล้วเลือกชื่อสตรีม

ค้นหากล้อง: ส่ง WS-Discovery Probe ตรงไปทีละ IP ในวง /24 (unicast) แทน multicast อย่างเดียว
เพราะเครื่องแม่ข่ายเปิด ufw ขาเข้า DROP: คำตอบของ multicast มาจาก IP กล้องซึ่งไม่ตรงกับปลายทางที่ส่ง → ถูกทิ้ง
(ตรวจ 11 ธ.ค.: multicast/broadcast ไม่มีใครตอบ · unicast ได้คำตอบจาก C320WS) · ยังส่ง multicast ด้วยเผื่อเครื่องที่ไม่มีไฟร์วอลล์
"""
import asyncio
import base64
import hashlib
import ipaddress
import logging
import os
import re
import socket
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import quote, unquote, urlsplit

import httpx

from .config import settings

log = logging.getLogger("go2rtc")

STREAM_RE = re.compile(r"^[a-z0-9_.-]{1,64}$")
WSD_PORT = 3702


class CameraError(Exception):
    """ข้อความภาษาไทยสำหรับแสดงผู้ใช้"""


def configured() -> bool:
    return bool(settings.go2rtc_url)


def _client(timeout: float = 10) -> httpx.AsyncClient:
    auth = (settings.go2rtc_user, settings.go2rtc_password) if settings.go2rtc_user else None
    return httpx.AsyncClient(base_url=settings.go2rtc_url, auth=auth, timeout=timeout)


# ---------- go2rtc API ----------
async def streams() -> dict[str, dict]:
    """{ชื่อสตรีม: {"online": ต่อกล้องอยู่ไหม, "host": IP กล้อง}} · ไม่มีรหัส (go2rtc ปิดรหัสใน url เอง)"""
    if not configured():
        return {}
    async with _client(5) as c:
        r = await c.get("/api/streams")
        r.raise_for_status()
    out = {}
    for name, v in (r.json() or {}).items():
        prods = (v or {}).get("producers") or []
        host = next((urlsplit(p.get("url", "")).hostname for p in prods if p.get("url")), None)
        out[name] = {"online": any(p.get("remote_addr") for p in prods), "host": host}
    return out


async def put_stream(name: str, src: str):
    async with _client() as c:
        r = await c.put("/api/streams", params={"name": name, "src": src})
        if r.status_code >= 400:
            raise CameraError(f"go2rtc ไม่รับสตรีม ({r.status_code})")


async def delete_stream(name: str):
    async with _client() as c:
        await c.delete("/api/streams", params={"src": name})


async def frame(name: str, timeout: float = 12) -> bytes:
    """ภาพนิ่ง 1 ภาพจากสตรีม · ใช้ตรวจว่าต่อกล้องได้จริง"""
    async with _client(timeout) as c:
        r = await c.get("/api/frame.jpeg", params={"src": name})
    if r.status_code != 200 or not r.content:
        raise CameraError("ต่อกล้องไม่ได้ ตรวจ IP ชื่อผู้ใช้ รหัสผ่าน หรือที่อยู่สตรีม")
    return r.content


# ---------- ONVIF ----------
def _ws_security(user: str, pw: str) -> str:
    nonce = os.urandom(16)
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + pw.encode()).digest()).decode()
    return ('<s:Header><Security xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd">'
            f"<UsernameToken><Username>{_xml(user)}</Username>"
            '<Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">'
            f"{digest}</Password>"
            '<Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">'
            f"{base64.b64encode(nonce).decode()}</Nonce>"
            '<Created xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">'
            f"{created}</Created></UsernameToken></Security></s:Header>")


def _xml(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


async def _soap(url: str, user: str, pw: str, body: str) -> str:
    env = (f'<?xml version="1.0" encoding="UTF-8"?><s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">'
           f"{_ws_security(user, pw)}<s:Body>{body}</s:Body></s:Envelope>")
    async with httpx.AsyncClient(timeout=6) as c:
        try:
            r = await c.post(url, content=env.encode(), headers={"Content-Type": "application/soap+xml"})
        except httpx.HTTPError:
            raise CameraError("ติดต่อกล้องไม่ได้ ตรวจว่ากล้องเปิดอยู่และอยู่วงเดียวกับเครื่องแม่ข่าย")
    if r.status_code in (400, 401, 403) or "NotAuthorized" in r.text:
        raise CameraError("ชื่อผู้ใช้หรือรหัสผ่านกล้องไม่ถูกต้อง (ใช้บัญชีกล้อง เช่น Camera Account ในแอป Tapo)")
    if r.status_code >= 400:
        raise CameraError(f"กล้องตอบผิดพลาด ({r.status_code})")
    return r.text


def _tag(xml: str, name: str) -> str | None:
    m = re.search(rf"<(?:\w+:)?{name}>([^<]*)</", xml)
    return m.group(1).strip() if m else None


async def onvif_info(xaddr: str, user: str, pw: str) -> dict:
    """ยี่ห้อ/รุ่น + รายการสตรีม RTSP (ไม่มีรหัสใน URL) จากกล้อง ONVIF"""
    u = urlsplit(xaddr)
    if u.scheme != "http" or not _lan_ip(u.hostname or ""):
        raise CameraError("ที่อยู่ ONVIF ต้องเป็นกล้องในวงบ้าน")
    base = f"http://{u.hostname}:{u.port or 80}"
    dev = await _soap(xaddr, user, pw, '<GetDeviceInformation xmlns="http://www.onvif.org/ver10/device/wsdl"/>')
    prof = await _soap(f"{base}/onvif/service", user, pw, '<GetProfiles xmlns="http://www.onvif.org/ver10/media/wsdl"/>')
    out = []
    for m in re.finditer(r"<(?:\w+:)?Profiles\b[^>]*token=\"([^\"]+)\"(.*?)</(?:\w+:)?Profiles>", prof, re.S):
        token, block = m.group(1), m.group(2)
        w, h = _tag(block, "Width"), _tag(block, "Height")
        r = await _soap(f"{base}/onvif/service", user, pw,
                        '<GetStreamUri xmlns="http://www.onvif.org/ver10/media/wsdl"><StreamSetup>'
                        '<Stream xmlns="http://www.onvif.org/ver10/schema">RTP-Unicast</Stream>'
                        '<Transport xmlns="http://www.onvif.org/ver10/schema"><Protocol>RTSP</Protocol></Transport>'
                        f"</StreamSetup><ProfileToken>{_xml(token)}</ProfileToken></GetStreamUri>")
        uri = _tag(r, "Uri")
        if uri and uri.startswith("rtsp://"):
            out.append({"profile": token, "uri": uri, "width": int(w) if w and w.isdigit() else None,
                        "height": int(h) if h and h.isdigit() else None})
    if not out:
        raise CameraError("กล้องไม่ส่งที่อยู่สตรีม RTSP มา ลองใส่ IP เอง")
    return {"manufacturer": _tag(dev, "Manufacturer"), "model": _tag(dev, "Model"), "streams": out}


# ---------- ค้นหากล้องในวง ----------
def _lan_ip(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.version == 4 and ip.is_private and not ip.is_loopback


def local_subnet() -> ipaddress.IPv4Network:
    if settings.camera_scan_subnet:
        return ipaddress.ip_network(settings.camera_scan_subnet, strict=False)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))          # ไม่ได้ส่งจริง แค่ให้ OS เลือกการ์ดเครือข่ายที่ใช้ออกเน็ต
        ip = s.getsockname()[0]
    finally:
        s.close()
    return ipaddress.ip_network(f"{ip}/24", strict=False)


def _probe_msg() -> bytes:
    # C320WS ตอบ Fault ถ้าไม่ระบุ Types → ระบุ NetworkVideoTransmitter (กล้อง) เสมอ
    return (f'<?xml version="1.0" encoding="UTF-8"?><e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
            'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
            'xmlns:dn="http://www.onvif.org/ver10/network/wsdl"><e:Header>'
            f"<w:MessageID>uuid:{uuid.uuid4()}</w:MessageID><w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>"
            "<w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>"
            "<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>").encode()


def parse_probe_match(ip: str, data: bytes) -> dict | None:
    t = data.decode("utf-8", "ignore")
    if "ProbeMatch" not in t:
        return None
    xaddrs = (_tag(t, "XAddrs") or "").split()
    scopes = (_tag(t, "Scopes") or "").split()
    sc = lambda k: next((s.rsplit("/", 1)[-1] for s in scopes if f"onvif.org/{k}/" in s), None)
    xaddr = next((x for x in xaddrs if urlsplit(x).hostname == ip), xaddrs[0] if xaddrs else f"http://{ip}/onvif/device_service")
    return {"ip": ip, "xaddr": xaddr, "name": unquote(sc("name") or "") or None, "hardware": unquote(sc("hardware") or "") or None}


def scan(net: ipaddress.IPv4Network, wait: float = 3.0) -> list[dict]:
    """ส่ง Probe ตรงไปทุก IP ในวง (+ multicast) แล้วเก็บคำตอบ · ใช้ใน thread"""
    if net.num_addresses > 1024:
        raise CameraError("วงเครือข่ายใหญ่เกินไป (เกิน /22) ตั้ง CAMERA_SCAN_SUBNET ให้แคบลง")
    msg, found = _probe_msg(), {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.2)

    def drain():
        while True:
            try:
                data, (ip, _) = s.recvfrom(65535)
            except (socket.timeout, BlockingIOError):
                return
            except OSError:
                return
            m = parse_probe_match(ip, data)
            if m:
                found[ip] = m

    try:
        try:
            s.sendto(msg, ("239.255.255.250", WSD_PORT))
        except OSError:
            pass
        for i, host in enumerate(net.hosts()):
            try:
                s.sendto(msg, (str(host), WSD_PORT))
            except OSError:
                pass
            if i % 32 == 31:
                drain()
        end = time.monotonic() + wait
        while time.monotonic() < end:
            drain()
    finally:
        s.close()
    return sorted(found.values(), key=lambda d: ipaddress.ip_address(d["ip"]))


async def discover() -> dict:
    net = local_subnet()
    t0 = time.monotonic()
    items = await asyncio.to_thread(scan, net)
    return {"subnet": str(net), "took_ms": round((time.monotonic() - t0) * 1000), "items": items}


# ---------- ประกอบ URL ----------
def rtsp_with_auth(uri: str, user: str, pw: str) -> str:
    u = urlsplit(uri)
    if u.scheme != "rtsp" or not u.hostname or not _lan_ip(u.hostname):
        raise CameraError("ที่อยู่สตรีมต้องเป็น rtsp:// ของกล้องในวงบ้าน")
    auth = f"{quote(user, safe='')}:{quote(pw, safe='')}@" if user else ""
    port = f":{u.port}" if u.port else ""
    q = f"?{u.query}" if u.query else ""
    return f"rtsp://{auth}{u.hostname}{port}{u.path or '/'}{q}"


def manual_uri(ip: str, port: int, path: str) -> str:
    if not _lan_ip(ip):
        raise CameraError("IP ต้องเป็นกล้องในวงบ้าน เช่น 192.168.1.x")
    path = path.strip().lstrip("/")
    if not re.fullmatch(r"[A-Za-z0-9_./?=&%-]{0,200}", path) or ".." in path:
        raise CameraError("ที่อยู่สตรีมไม่ถูกต้อง เช่น stream1")
    return f"rtsp://{ip}:{port}/{path}"
