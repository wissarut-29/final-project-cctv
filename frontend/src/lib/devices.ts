/* สถานะอุปกรณ์ทั้งระบบจาก /health + สถานะสด (S) · ใช้ร่วมกันระหว่างหน้าสุขภาพ (ผังบ้าน) และแดชบอร์ด (แถบอุปกรณ์) */
import type { Dev, St } from "../components/NetworkMap";

export const ST_TH: Record<string, [string, string]> = { ok: ["ปกติ", "bg-acc-tint text-acc"], unknown: ["ยังไม่เคยรายงาน", "bg-grey-tint text-grey"], degraded: ["ช้ากว่าปกติ", "bg-amber-tint text-amber"], down: ["ขาดการติดต่อ", "bg-red-tint text-red"], idle: ["จำลอง", "bg-grey-tint text-grey"] };

export function buildDevices(h: any, S: any) {
  const by = (n: string) => h.components.find((c: any) => c.component === n) || {};
  const stale = (c: any, max: number) => (c.status === "ok" && c.age_s != null && c.age_s > max ? "down" : c.status || "unknown");
  const met = (c: any) => { const m = c.metrics || {}; return [m.fps && `${m.fps} FPS`, m.latency_ms && `ตอบ ${(m.latency_ms / 1000).toFixed(1)} วินาที`, m.rssi && `สัญญาณ ${m.rssi} dBm`, m.used_pct && `ใช้ ${m.used_pct}%`, m.resolution && `${m.resolution} · ${m.codec || ""}`, m.model].filter(Boolean).join(" · ") || "–"; };
  const th = (s: string) => ST_TH[s]?.[0] || s;
  const ago = (c: any) => (c.age_s != null ? `ติดต่อล่าสุด ${c.age_s} วินาทีที่แล้ว` : "ยังไม่เคยรายงาน");
  const cam = by("cam:front"), camS = stale(cam, 30) as St, espS = stale(by("esp32"), 15) as St;
  const pipeS = stale(by("pipeline"), 30), vlmS = stale(by("vlm"), 60);
  const serverS: St = [stale(by("db"), 120), stale(by("disk"), 120), pipeS].includes("down") ? "down" : vlmS !== "ok" ? "degraded" : "ok";
  const routerS: St = camS === "ok" || espS === "ok" ? "ok" : camS === "down" && espS === "down" ? "down" : "unknown";
  const lineS: St = h.line_configured ? "ok" : "idle";
  const sirenS: St = S.siren ? "down" : espS === "ok" ? "ok" : "unknown";

  const devs: Dev[] = [
    { id: "server", name: "เครื่องแม่ข่าย (PC + GPU)", short: "แม่ข่าย AI", img: "health/server.webp", x: 490, y: 138, st: serverS, chip: serverS === "degraded" ? "VLM มีปัญหา" : th(serverS),
      lines: [`ตัวตรวจจับ YOLO: ${th(pipeS)} · ${met(by("pipeline"))}`, `VLM: ${th(vlmS)} · ${met(by("vlm"))}`, `ดิสก์: ${met(by("disk"))} · ฐานข้อมูล: ${th(stale(by("db"), 120))}`, "รัน go2rtc · YOLO · VLM · FastAPI · ฐานข้อมูล"] },
    { id: "router", name: "เราเตอร์ Wi-Fi", short: "เราเตอร์", img: "health/router.webp", x: 650, y: 150, st: routerS, chip: routerS === "ok" ? "ปกติ" : routerS === "down" ? "ขาดการติดต่อ" : "ไม่ทราบ",
      lines: ["ไม่มีตัววัดโดยตรง ประเมินจากกล้องและตู้ที่ต่อผ่าน", "กล้อง: สาย LAN · ตู้ควบคุม: Wi-Fi · ออกเน็ตไปบริการ LINE"] },
    { id: "cam", name: "กล้องหน้าบ้าน", short: "กล้อง", img: "health/camera.webp", x: 668, y: 512, st: camS, chip: th(camS),
      lines: [met(cam), ago(cam), `ไฟ LED กล้อง ${S.spotlight ? "เปิด" : "ปิด"}`, "ส่งภาพผ่านสาย LAN เข้าเราเตอร์ → เครื่องแม่ข่าย"] },
    { id: "box", name: "ตู้ควบคุม ESP32", short: "ตู้ควบคุม", img: "health/controlbox.webp", x: 1100, y: 196, st: espS, chip: th(espS),
      lines: [met(by("esp32")), ago(by("esp32")), "รับคำสั่งทาง Wi-Fi (MQTT)", "ไฟบนฝา: ไฟเลี้ยง · Wi-Fi · MQTT · ไซเรน"] },
    { id: "siren", name: "ไซเรน 12V", short: S.siren ? "ไซเรนดัง!" : "ไซเรน", img: "health/siren.webp", x: 1176, y: 440, st: sirenS, chip: S.siren ? "กำลังดัง" : espS === "ok" ? "พร้อม" : "ไม่ทราบ",
      lines: [S.siren ? "ไซเรนกำลังทำงาน" : "เงียบ รอคำสั่ง", "ต่อสายไฟจากรีเลย์ในตู้ควบคุม", h.siren_box_ok ? "" : "ตู้ขาดการติดต่อ: ใช้ไซเรนกล้องสำรอง"].filter(Boolean) },
    { id: "cloud", name: "อินเทอร์เน็ต", short: "อินเทอร์เน็ต", img: "health/cloud.webp", x: 1280, y: 176, below: true, st: lineS, chip: h.line_configured ? "ใช้ส่ง LINE" : "จำลองการส่ง",
      lines: ["ทางออกไปบริการ LINE", "ระบบยังไม่ได้วัดสถานะเน็ตโดยตรง"] },
    { id: "phone", name: "มือถือเจ้าของบ้าน (LINE)", short: "LINE", img: "health/phone.webp", x: 1515, y: 290, below: true, st: lineS, chip: h.line_configured ? "พร้อมส่ง" : "จำลองการส่ง",
      lines: [`โควตาเดือนนี้ ${h.line_quota.used}/${h.line_quota.limit}`, "รับแจ้งเตือนน่าสงสัยและผู้บุกรุก"] },
  ];
  return { devs, by, stale, met, camS, espS, serverS, lineS };
}
