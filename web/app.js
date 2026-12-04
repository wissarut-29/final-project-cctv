/* หน้าเว็บของระบบจริง: ดึงข้อมูลจาก /api/v1 และรับเหตุการณ์สดทาง /ws
   หน้าตาเหมือน mockup (สเปก §6.4) · ข้อความไทยของ behavior อยู่ที่นี่ ฐานข้อมูลเก็บแค่รหัส (สเปก §2.2) */
"use strict";

const API = "/api/v1", TZ = "Asia/Bangkok";
const APP = { name: "AI-IDS", sub: "ระบบตรวจจับผู้บุกรุกด้วยปัญญาประดิษฐ์" };
const LV = {
  NORMAL: { th: "ปกติ", icon: "circle-check", c: "var(--grey)" },
  SUSPICIOUS: { th: "น่าสงสัย", icon: "eye", c: "var(--amber)" },
  INTRUDER: { th: "ผู้บุกรุก", icon: "siren", c: "var(--red)" },
  FAIL_SAFE: { th: "ระบบขัดข้อง", icon: "plug-zap", c: "var(--purple)" },
};
const ST = { open: "ยังเปิดอยู่", acked: "รับทราบแล้ว", closed: "ปิดแล้ว" };
const MODES = { home: { th: "อยู่บ้าน", icon: "house" }, away: { th: "ไม่อยู่บ้าน", icon: "door-open" } };  // 2 โหมดตามเล่มบทที่ 1
const STATUS = {
  off: { cls: "s-off", icon: "shield-off", title: "ปิดการเฝ้า" },
  armed: { cls: "s-armed", icon: "shield-check", title: "เฝ้าอยู่" },
  partial: { cls: "s-partial", icon: "shield-alert", title: "เฝ้าบางส่วน" },
  down: { cls: "s-down", icon: "shield-x", title: "ไม่ได้เฝ้า" },
  unknown: { cls: "s-unknown", icon: "wifi-off", title: "ไม่ทราบสถานะ" },
};
const BEH = {
  // พฤติกรรม 4 แบบตามเล่ม + เหตุจากระบบ
  delivery: "พนักงานส่งพัสดุหรือส่งอาหาร", person_passing: "บุคคลเดินผ่าน", person_left: "บุคคลออกจากพื้นที่", camera_online: "กล้องกลับมาใช้งานได้",
  loitering: "บุคคลเดินวนเวียนหน้าบ้าน", face_covered_in_zone: "บุคคลสวมหมวกนิรภัยหรือปิดบังใบหน้า",
  vlm_not_intrusion: "ข้ามแนวรั้ว แต่ VLM วิเคราะห์ว่าไม่ใช่การบุกรุก",
  fence_cross: "บุคคลเดินข้ามแนวรั้วเข้ามาในบ้าน", climbing: "บุคคลปีนรั้ว",
  camera_offline: "กล้องขาดการเชื่อมต่อ", camera_blocked: "มีสิ่งบดบังหน้ากล้อง", pipeline_down: "ตัวตรวจจับหยุดทำงาน",
  vlm_down: "แบบจำลองภาษาภาพไม่ตอบ", device_offline: "ตู้ควบคุมขาดการติดต่อ", disk_low: "พื้นที่ดิสก์ใกล้เต็ม", server_back: "เครื่องแม่ข่ายกลับมาทำงาน",
  // รายการจากข้อมูลรุ่นก่อน แสดงชื่อกลางเพื่อไม่ให้สับสนกับระบบปัจจุบัน
  night_entry: "เหตุการณ์ก่อนปรับปรุงระบบ", front_door_short: "เหตุการณ์ก่อนปรับปรุงระบบ",
  door_open_motion: "เหตุการณ์ก่อนปรับปรุงระบบ", entry_pending: "เหตุการณ์ก่อนปรับปรุงระบบ",
};
const SRC = { "cam:front": "กล้องหน้าบ้าน", system: "ระบบ" };
const sourceLabel = (source) => SRC[source] || "ระบบ";
const VLM_STATE = { waiting: "กำลังรอ VLM วิเคราะห์", confirmed: "VLM ยืนยันการบุกรุก", rejected: "VLM ว่าไม่ใช่การบุกรุก", timeout: "VLM ไม่ตอบ ถือเป็นผู้บุกรุก" };
const REASON = { pet: "สัตว์เลี้ยง", delivery: "คนส่งของ", household: "คนในบ้าน", vehicle: "รถ", shadow_light: "เงาหรือแสง", weather: "ฝนหรือลม", other: "อื่น ๆ" };
const VERDICT = { true_positive: "เหตุจริง", false_positive: "แจ้งเตือนผิด", uncertain: "ไม่แน่ใจ" };
const COMP = { "cam:front": "กล้องหน้าบ้าน (go2rtc)", pipeline: "ตัวตรวจจับ YOLO11", vlm: "แบบจำลองภาษาภาพ", esp32: "ตู้ควบคุม ESP32", disk: "พื้นที่ดิสก์", db: "ฐานข้อมูล" };

/* ---------- ไอคอน (เส้นแบบ Lucide, ISC license) ---------- */
const P = {
  "layout-dashboard": '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
  siren: '<path d="M7 18v-6a5 5 0 1 1 10 0v6"/><path d="M5 21a1 1 0 0 1-1-1v-1a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v1a1 1 0 0 1-1 1z"/><path d="M21 12h1"/><path d="M18.5 4.5 18 5"/><path d="M2 12h1"/><path d="M12 2v1"/><path d="m4.93 4.93.71.71"/><path d="M12 12v6"/>',
  chart: '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M8 17V9"/><path d="M13 17V5"/><path d="M18 17v-3"/>',
  "file-text": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
  "heart-pulse": '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/><path d="M3.22 12H9.5l.5-1 2 4.5 2-7 1.5 3.5h5.27"/>',
  settings: '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
  bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
  "shield-check": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
  "shield-alert": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="M12 8v4"/><path d="M12 16h.01"/>',
  "shield-x": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m14.5 9.5-5 5"/><path d="m9.5 9.5 5 5"/>',
  "shield-off": '<path d="m2 2 20 20"/><path d="M5 5a1 1 0 0 0-1 1v7c0 5 3.5 7.5 7.67 8.94a1 1 0 0 0 .67.01c2.35-.82 4.48-1.97 5.9-3.71"/><path d="M9.309 3.652A12.252 12.252 0 0 0 11.24 2.28a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1v7a9.784 9.784 0 0 1-.08 1.264"/>',
  "wifi-off": '<path d="M12 20h.01"/><path d="M8.5 16.429a5 5 0 0 1 7 0"/><path d="M5 12.859a10 10 0 0 1 5.17-2.69"/><path d="M19 12.859a10 10 0 0 0-2.007-1.523"/><path d="M2 8.82a15 15 0 0 1 4.177-2.643"/><path d="M22 8.82a15 15 0 0 0-11.288-3.764"/><path d="m2 2 20 20"/>',
  "circle-check": '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
  eye: '<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/>',
  "plug-zap": '<path d="M6.3 20.3a2.4 2.4 0 0 0 3.4 0L12 18l-6-6-2.3 2.3a2.4 2.4 0 0 0 0 3.4Z"/><path d="m2 22 3-3"/><path d="M7.5 13.5 10 11"/><path d="M10.5 16.5 13 14"/><path d="m18 3-4 4h6l-4 4"/>',
  house: '<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  "door-open": '<path d="M13 4h3a2 2 0 0 1 2 2v14"/><path d="M2 20h3"/><path d="M13 20h9"/><path d="M10 12v.01"/><path d="M13 4.562v16.157a1 1 0 0 1-1.242.97L5 20V5.562a2 2 0 0 1 1.515-1.94l4-1A2 2 0 0 1 13 4.561Z"/>',
  moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
  clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
  timer: '<line x1="10" x2="14" y1="2" y2="2"/><line x1="12" x2="15" y1="14" y2="11"/><circle cx="12" cy="14" r="8"/>',
  "chevron-right": '<path d="m9 18 6-6-6-6"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  video: '<path d="m16 13 5.223 3.482a.5.5 0 0 0 .777-.416V7.87a.5.5 0 0 0-.752-.432L16 10.5"/><rect x="2" y="6" width="14" height="12" rx="2"/>',
  lightbulb: '<path d="M9 18h6"/><path d="M10 22h4"/><path d="M15.1 14a7 7 0 1 0-6.2 0c.6.4 1.1 1.1 1.1 2h4c0-.9.5-1.6 1.1-2Z"/>',
  radio: '<path d="M4.9 19.1C1 15.2 1 8.8 4.9 4.9"/><path d="M7.8 16.2c-2.3-2.3-2.3-6.1 0-8.5"/><circle cx="12" cy="12" r="2"/><path d="M16.2 7.8c2.3 2.3 2.3 6.1 0 8.5"/><path d="M19.1 4.9C23 8.8 23 15.1 19.1 19"/>',
  server: '<rect width="20" height="8" x="2" y="2" rx="2"/><rect width="20" height="8" x="2" y="14" rx="2"/><path d="M6 6h.01"/><path d="M6 18h.01"/>',
  globe: '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/>',
  message: '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>',
  send: '<path d="M14.536 21.686a.5.5 0 0 0 .937-.024l6.5-19a.496.496 0 0 0-.635-.635l-19 6.5a.5.5 0 0 0-.024.937l7.93 3.18a2 2 0 0 1 1.112 1.11z"/><path d="m21.854 2.147-10.94 10.939"/>',
  spline: '<circle cx="19" cy="5" r="2"/><circle cx="5" cy="19" r="2"/><path d="M5 17A12 12 0 0 1 17 5"/>',
  "square-dashed": '<path d="M5 3a2 2 0 0 0-2 2"/><path d="M19 3a2 2 0 0 1 2 2"/><path d="M21 19a2 2 0 0 1-2 2"/><path d="M5 21a2 2 0 0 1-2-2"/><path d="M9 3h1"/><path d="M9 21h1"/><path d="M14 3h1"/><path d="M14 21h1"/><path d="M3 9v1"/><path d="M21 9v1"/><path d="M3 14v1"/><path d="M21 14v1"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-2.64-6.36L21 8"/><polyline points="21 3 21 8 16 8"/>',
  trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
  lock: '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
  flask: '<path d="M10 2v7.527a2 2 0 0 1-.211.896L4.72 20.55a1 1 0 0 0 .9 1.45h12.76a1 1 0 0 0 .9-1.45l-5.069-10.127A2 2 0 0 1 14 9.527V2"/><path d="M8.5 2h7"/><path d="M7 16h10"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  "log-in": '<path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/><polyline points="10 17 15 12 10 7"/><line x1="15" x2="3" y1="12" y2="12"/>',
  "log-out": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" x2="9" y1="12" y2="12"/>',
  "image-off": '<line x1="2" x2="22" y1="2" y2="22"/><path d="M10.41 10.41a2 2 0 1 1-2.83-2.83"/><line x1="13.5" x2="6" y1="13.5" y2="21"/><line x1="18" x2="21" y1="12" y2="15"/><path d="M3.59 3.59A1.99 1.99 0 0 0 3 5v14a2 2 0 0 0 2 2h14c.55 0 1.052-.22 1.41-.59"/><path d="M21 15V5a2 2 0 0 0-2-2H9"/>',
};
const ic = (n, cls = "") => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${P[n] || ""}</svg>`;
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* ---------- เวลา (เก็บ UTC แสดงเวลาไทย ปี พ.ศ.) ---------- */
let SKEW = 0;
const nowMs = () => Date.now() + SKEW;
const fT = (iso) => (iso ? new Date(iso).toLocaleTimeString("th-TH", { timeZone: TZ, hour12: false }) : "–");
const fHM = (iso) => (iso ? new Date(iso).toLocaleTimeString("th-TH", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false }) : "–");
const fD = (ms) => new Date(ms).toLocaleDateString("th-TH", { timeZone: TZ, weekday: "short", day: "numeric", month: "short", year: "numeric" });
const dayKey = (ms) => new Date(ms).toLocaleDateString("en-CA", { timeZone: TZ });
function fDay(iso) {
  const k = dayKey(Date.parse(iso)), t = dayKey(nowMs()), y = dayKey(nowMs() - 864e5);
  if (k === t) return "วันนี้";
  if (k === y) return "เมื่อวาน";
  return new Date(iso).toLocaleDateString("th-TH", { timeZone: TZ, weekday: "short", day: "numeric", month: "short" });
}
const mmss = (s) => `${Math.floor(Math.max(0, s) / 60)}:${String(Math.max(0, Math.floor(s)) % 60).padStart(2, "0")}`;
const secsLeft = (iso) => Math.max(0, Math.round((Date.parse(iso) - nowMs()) / 1000));

/* ---------- สถานะของหน้าเว็บ ---------- */
let ME = null, S = null, LIST = [], OPEN = [], DETAIL = null, SUMMARY = null, QUALITY = null, HEALTH = null, NOTIFY = null;
let SCENES = null, RUNNING = null, THEME = "light", DEMO_OPEN = false, DEMO_SEED = true;
let PLAN_OPEN = false, STATS_OPEN = false, LAST_INC = null, RECENT = [], TODAY_HEAT = null, LAST_VLM = null;
let WS = null, WS_OK = false, LAST_MSG = 0, LAST_STATUS_AT = null, BACKOFF = 1000;
const F = { level: "", status: "", days: 7 };

async function api(path, { method = "GET", body, headers = {} } = {}) {
  const r = await fetch(API + path, { method, credentials: "same-origin", headers: { ...(body ? { "Content-Type": "application/json" } : {}), ...headers }, body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/auth/login") { ME = null; if (!location.hash.startsWith("#/login")) location.hash = "#/login"; }
  if (!r.ok) throw Object.assign(new Error(j.error?.message || `เกิดข้อผิดพลาด (${r.status})`), { code: j.error?.code, status: r.status });
  return j;
}

/* ---------- ส่วนประกอบ ---------- */
const lvChip = (lv) => `<span class="chip lv-${lv}">${ic(LV[lv].icon)}${LV[lv].th}</span>`;
const stTxt = (st) => (st === "open" ? `<span class="open-txt">${ST[st]}</span>` : `<span class="muted">${ST[st]}</span>`);
const title = (i) => BEH[i.behavior] || i.behavior;
const BOXC = { INTRUDER: "#FF5A5A", SUSPICIOUS: "#F4B740", NORMAL: "#C9D3CE" };

function scene(key = "front") {
  if (key !== "front") {
    // ฉากของกล้องสาธิต: ทางเดิน/โรงรถ แบบรูปทรงเรียบ ๆ
    const garage = key === "garage";
    return `<svg class="scene" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <rect width="1600" height="900" fill="${garage ? "#1C2421" : "#202924"}"/>
      <polygon points="0,900 1600,900 ${garage ? "1600,420 0,420" : "1100,180 500,180"}" fill="${garage ? "#262F2B" : "#2A332F"}"/>
      ${garage ? '<rect x="120" y="120" width="1360" height="300" fill="#2E3834"/><rect x="200" y="160" width="520" height="260" fill="#232B27"/><rect x="880" y="160" width="520" height="260" fill="#232B27"/>' : '<rect x="0" y="0" width="420" height="900" fill="#2C3631"/><rect x="1180" y="0" width="420" height="900" fill="#29322E"/><rect x="460" y="40" width="680" height="140" fill="#323D38"/>'}
    </svg>`;
  }
  return `<svg class="scene" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <rect width="1600" height="900" fill="#1E2723"/><rect width="1600" height="380" fill="#28322D"/>
    <polygon points="0,900 1600,900 1600,560 0,620" fill="#202925"/><polygon points="0,620 1600,560 1600,540 0,600" fill="#33403A"/>
    <rect x="980" y="150" width="520" height="420" fill="#2E3934"/><rect x="1130" y="300" width="130" height="250" fill="#1A221E"/><rect x="1320" y="250" width="120" height="90" fill="#3A4741"/>
    ${Array.from({ length: 22 }, (_, k) => `<rect x="${70 + k * 40}" y="${330 - k * 1.1}" width="10" height="${270 + k * 0.6}" fill="#3C4943"/>`).join("")}
    <rect x="60" y="320" width="900" height="12" fill="#46544D"/><rect x="60" y="560" width="900" height="10" fill="#46544D"/>
    <rect x="40" y="290" width="34" height="330" fill="#4A5852"/><rect x="950" y="290" width="34" height="330" fill="#4A5852"/>
  </svg>`;
}
function cam({ det = null, big = true, offline = false, still = false, at = null } = {}) {
  let box = "";
  if (det && det.bbox) {
    const [x1, y1, x2, y2] = det.bbox, col = BOXC[det.level] || "#FF5A5A";
    const label = `บุคคล ${det.confidence != null ? det.confidence.toFixed(2) : ""}`.trim();
    box = `<rect x="${x1 * 1600}" y="${y1 * 900}" width="${(x2 - x1) * 1600}" height="${(y2 - y1) * 900}" fill="none" stroke="${col}" stroke-width="5" rx="4"/>
      <rect x="${x1 * 1600}" y="${y1 * 900 - 56}" width="${label.length * 24 + 28}" height="50" rx="8" fill="${col}"/>
      <text x="${x1 * 1600 + 14}" y="${y1 * 900 - 20}" fill="#120C0C" font-size="34" font-weight="600" font-family="IBM Plex Sans Thai">${label}</text>`;
  }
  return `<div class="cam"><div class="photo" data-photo></div>${scene()}
    <svg class="ov" viewBox="0 0 1600 900" preserveAspectRatio="none" aria-hidden="true">
      ${privacyShapes(camByKey("front")?.zones)}${box}
    </svg>
    ${offline ? `<div class="offline">${ic("wifi-off", "lg")}<div><b>กล้องหน้าบ้านขาดการเชื่อมต่อ</b><br><span style="opacity:.85">กำลังลองเชื่อมต่อใหม่ · ระหว่างนี้ระบบตรวจจับไม่ได้ (แจ้ง LINE แล้ว)</span></div></div>` : ""}
    <span class="badge tl">${still ? ic("clock", "sm") + "ภาพนิ่ง" : '<i class="live-dot"></i>สด'} · กล้องหน้าบ้าน</span>
    ${big && !offline ? `<span class="badge tr">${ic("video", "sm")}ภาพตัวอย่าง (ยังไม่ต่อกล้อง)</span>` : ""}
    ${at ? `<span class="badge bl at"><time datetime="${esc(at)}">ภาพ ณ ${fDay(at)} ${fT(at)}</time></span>` : still ? "" : `<span class="badge bl"><time data-clock-full>${fD(nowMs())} ${fT(new Date(nowMs()).toISOString())}</time></span>`}
  </div>`;
}
function thumb(i) {
  if (!i.camera_id || !i.bbox || i.level === "FAIL_SAFE") return `<div class="thumb noimg">${ic("image-off")}</div>`;
  const [x1, y1, x2, y2] = i.bbox, col = BOXC[i.level] || "#C9D3CE";
  return `<div class="thumb"><div class="photo" data-photo style="position:absolute;inset:0;background-size:cover;background-position:center"></div>
  <svg viewBox="0 0 160 90" style="position:absolute;inset:0;width:100%;height:100%" aria-hidden="true"><polygon points="0,62 160,56 160,90 0,90" fill="#202925"/><rect x="${x1 * 160}" y="${y1 * 90}" width="${(x2 - x1) * 160}" height="${(y2 - y1) * 90}" fill="none" stroke="${col}" stroke-width="2"/></svg></div>`;
}
/* อุปกรณ์เตือนภัย 3 ชนิดตามเล่ม 1.3.1 ข้อ 4 + กล้อง · [คลาสจุด, ชื่อ, สถานะ] */
function alertDevices() {
  const camOk = S.camera_online, p = S.pending;
  const sirenTxt = !S.esp32_online ? "ตู้ควบคุมขาดการติดต่อ" : S.siren ? "กำลังดัง" : p?.siren_deadline ? "กำลังนับถอยหลัง" : "พร้อมทำงาน";
  return [
    [camOk ? "ok" : "alert", "กล้องหน้าบ้าน", camOk ? "ส่งภาพปกติ" : "ขาดการเชื่อมต่อ"],
    [S.spotlight ? "warn" : camOk ? "ok" : "idle", "ไฟ LED ในตัวกล้อง", S.spotlight ? "เปิดอยู่" : "ปิด"],
    [!S.esp32_online ? "warn" : S.siren ? "alert" : p?.siren_deadline ? "warn" : "ok", "ไซเรนภายนอก 12V (ตู้ควบคุม)", sirenTxt],
    [camOk ? "idle" : "warn", "ไซเรนในตัวกล้อง (สำรอง)", camOk ? "ใช้เมื่อตู้ควบคุมไม่ตอบ" : "ใช้ไม่ได้ (กล้องหลุด)"],
  ];
}

/* ---------- กราฟ ---------- */
function stackedBars(days) {
  const W = 640, H = 250, L = 36, B = 34, T = 24, bw = 44, step = (W - L - 16) / days.length;
  const tot = days.map((d) => d.SUSPICIOUS + d.INTRUDER + d.FAIL_SAFE), max = Math.max(4, Math.ceil(Math.max(...tot) / 2) * 2);
  const y = (v) => H - B - (v / max) * (H - B - T);
  let g = "";
  for (let v = 0; v <= max; v += max > 10 ? 4 : 2) g += `<line class="gl" x1="${L}" x2="${W - 8}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
  let bars = "";
  days.forEach((d, k) => {
    const x = L + k * step + (step - bw) / 2; let acc = 0;
    [["SUSPICIOUS", "var(--amber)"], ["INTRUDER", "var(--red)"], ["FAIL_SAFE", "var(--purple)"]].forEach(([n, c]) => {
      const v = d[n]; if (!v) return;
      bars += `<rect x="${x}" y="${y(acc + v)}" width="${bw}" height="${y(acc) - y(acc + v)}" fill="${c}" rx="3"><title>${LV[n].th} ${v}</title></rect>`; acc += v;
    });
    const lbl = new Date(d.date + "T12:00:00+07:00").toLocaleDateString("th-TH", { timeZone: TZ, weekday: "short", day: "numeric" });
    bars += `<text class="val" x="${x + bw / 2}" y="${y(acc) - 6}" text-anchor="middle">${acc}</text><text x="${x + bw / 2}" y="${H - 12}" text-anchor="middle">${lbl}</text>`;
  });
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="จำนวนเหตุการณ์ต่อวันแยกตามระดับ">${g}${bars}</svg>`;
}
function heat(m) {
  const days = ["จ.", "อ.", "พ.", "พฤ.", "ศ.", "ส.", "อา."], W = 640, H = 200, L = 34, T = 8, cw = (W - L - 4) / 24, ch = (H - T - 24) / 7;
  const max = Math.max(1, ...m.flat()); let s = "";
  days.forEach((d, r) => {
    s += `<text x="${L - 6}" y="${T + r * ch + ch / 2 + 4}" text-anchor="end">${d}</text>`;
    for (let h = 0; h < 24; h++) {
      const v = m[r][h], a = v ? 0.25 + 0.65 * (v / max) : 0;
      s += `<rect x="${L + h * cw + 1}" y="${T + r * ch + 1}" width="${cw - 2}" height="${ch - 2}" rx="3" fill="${v ? `color-mix(in srgb,var(--ink) ${Math.round(a * 100)}%,var(--surface))` : "var(--grey-tint)"}"><title>${d} ${h}:00 · ${v} เรื่อง</title></rect>`;
    }
  });
  for (let h = 0; h < 24; h += 3) s += `<text x="${L + h * cw + cw / 2}" y="${H - 6}" text-anchor="middle">${String(h).padStart(2, "0")}</text>`;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="ช่วงเวลาที่เกิดเหตุการณ์ วัน × ชั่วโมง">${s}</svg>`;
}
function hbars(rows) {
  if (!rows.length) return `<p class="muted">ยังไม่มีข้อมูลในช่วงนี้</p>`;
  const W = 640, L = 230, rh = 34, H = rows.length * rh + 8, max = Math.max(...rows.map((r) => r[1]), 1);
  let s = "";
  rows.forEach((r, k) => {
    const w = (r[1] / max) * (W - L - 60), y = k * rh + 6;
    s += `<text x="${L - 12}" y="${y + 18}" text-anchor="end" style="fill:var(--ink)">${esc(r[0])}</text><rect x="${L}" y="${y + 5}" width="${Math.max(w, 2)}" height="18" rx="4" fill="${r[2]}"/><text class="val" x="${L + w + 8}" y="${y + 19}">${r[1]}</text>`;
  });
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img">${s}</svg>`;
}
const quotaBar = (q) => `<div><div class="row small" style="justify-content:space-between"><span>โควตา LINE เดือนนี้</span><span class="num">${q.used} / ${q.limit} ข้อความ</span></div><div class="bar" style="margin-top:6px"><i style="width:${Math.min(100, (q.used / q.limit) * 100)}%;${q.used / q.limit >= 0.8 ? "background:var(--amber)" : ""}"></i></div></div>`;
const protoNote = (t) => `<div class="proto-note">${ic("info", "sm")}${t}</div>`;

/* ---------- หน้า ---------- */
function pageDashboard() {
  const m = MODES[S.mode], t = S.today;
  const front = camByKey("front") || CONFIG?.cameras[0];
  const pending = OPEN.filter((i) => i.status === "open").length;
  const modeNote = S.mode_source === "user" ? `ตั้งเองเวลา ${fHM(S.mode_set_at)}` : S.mode_source === "schedule" ? "ตามตารางเวลา" : `ตั้งโดยระบบเวลา ${fHM(S.mode_set_at)}`;
  return glassDashboard(front, m, modeNote, pending);
}
/* โครงหน้าแดชบอร์ดตามแบบร่าง Claude Design (กระจก สีเขียว) · ข้อมูลและกติกาตามระบบจริง
   แถว 1: กล้อง (2 ช่อง) + เหตุการณ์ที่ต้องดู · แถว 2: การตรวจจับรายชั่วโมง (2 ช่อง) + อุปกรณ์เตือนภัย · แถว 3: ตัวเลขวันนี้ (2 ช่อง) + คำอธิบาย VLM */
function glassDashboard(front, m, modeNote, pending) {
  const t = S.today, camOn = Object.values(S.cameras_online || {}), canAct = ME.role !== "viewer";
  const top = OPEN.find((i) => i.status === "open") || OPEN[0];
  const tone = (lv) => (lv === "INTRUDER" ? "red" : lv === "SUSPICIOUS" ? "amber" : lv === "FAIL_SAFE" ? "purple" : "grey");
  const lineNote = (i) => (i.level === "INTRUDER" && S.siren?.incident_id === i.id ? "ไซเรนกำลังดัง" : i.level === "INTRUDER" && S.pending?.incident_id === i.id && S.pending.siren_deadline ? "ไซเรนกำลังนับถอยหลัง" : ST[i.status]);
  const attention = top
    ? `<div class="g-alert g-${tone(top.level)}">
        <div class="g-alert-h">${lvChip(top.level)}<span class="small muted">${fHM(top.started_at)} · ${esc(SRC[top.source] || top.source)}</span></div>
        <b>${esc(title(top))}</b>
        <div class="small muted">${lineNote(top)}${pending > 1 ? ` · ยังไม่รับทราบอีก ${pending - 1} เรื่อง` : ""}</div>
        <div class="row" style="gap:8px;margin-top:10px;flex-wrap:wrap">
          <a class="btn sm" href="#/incidents/${top.id}">${ic("eye", "sm")}ดูหลักฐาน</a>
          ${canAct && top.status === "open" ? `<button class="btn sm primary" type="button" data-ack-id="${top.id}">${ic("check", "sm")}รับทราบ</button>` : ""}
        </div></div>`
    : nowCard();
  const recent = RECENT.filter((i) => !top || i.id !== top.id).slice(0, 3);
  const hours = TODAY_HEAT || Array(24).fill(0), max = Math.max(1, ...hours), nowH = +new Date(nowMs()).toLocaleString("en-GB", { timeZone: TZ, hour: "2-digit", hour12: false }) % 24;
  const bw = 640 / 24;
  const bars = hours.map((v, h) => { const hh = Math.max(v ? 8 : 3, (v / max) * 96); return `<rect x="${h * bw + 3}" y="${110 - hh}" width="${bw - 6}" height="${hh}" rx="5" fill="${h === nowH ? "var(--green)" : v ? "var(--line-strong)" : "var(--line)"}"><title>${String(h).padStart(2, "0")}:00 · ${v} เรื่อง</title></rect>`; }).join("")
    + [0, 6, 12, 18, 23].map((h) => `<text x="${h * bw + bw / 2}" y="128" text-anchor="middle" font-size="11" fill="var(--muted)">${String(h).padStart(2, "0")}</text>`).join("");
  const vlm = LAST_VLM
    ? `<p class="g-vlm">${esc(LAST_VLM.ev.vlm_text)}</p>
       <div class="small muted" style="margin-top:auto">${esc(title(LAST_VLM.inc))} · ${fDay(LAST_VLM.ev.ts)} ${fHM(LAST_VLM.ev.ts)}${LAST_VLM.ev.vlm_latency_ms ? ` · ใช้เวลา ${(LAST_VLM.ev.vlm_latency_ms / 1000).toFixed(1)} วินาที` : ""}</div>
       <a class="small" href="#/incidents/${LAST_VLM.inc.id}">ดูเหตุการณ์ ${ic("chevron-right", "sm")}</a>`
    : `<p class="small muted">ยังไม่มีผลวิเคราะห์จาก VLM ใน 30 วันที่ผ่านมา</p>`;
  return `
  <div class="gdash">
    <section class="card g-cam" aria-labelledby="h-camera">
      <div class="card-h"><h2 id="h-camera">${esc(front?.name || "กล้องหน้าบ้าน")}</h2>${S.spotlight ? `<span class="chip lv-SUSPICIOUS">${ic("lightbulb", "sm")}ไฟ LED กล้องเปิด</span>` : ""}<a class="act" href="#/cameras">ดูกล้องทั้งหมด ${ic("chevron-right", "sm")}</a></div>
      ${feed(front)}
      <div class="g-mode">
        <div class="seg" role="group" aria-label="เลือกโหมด">
          ${Object.entries(MODES).map(([k, v]) => `<button type="button" data-mode="${k}" aria-pressed="${S.mode === k}" ${canAct ? "" : "disabled"}>${ic(v.icon)}${v.th}</button>`).join("")}
        </div>
        <p class="mode-help"><b>ขณะนี้: ${m.th}</b> · ${modeNote}<br>${S.mode === "home" ? "บันทึกเหตุ แจ้งเฉพาะผู้บุกรุก ไม่เปิดไซเรน" : "แจ้งเหตุน่าสงสัยและผู้บุกรุก ไซเรนดังหลังนับถอยหลัง 30 วินาที · เปลี่ยนเป็นอยู่บ้านต้องใส่ PIN"}</p>
      </div>
    </section>

    <section class="card g-att" aria-labelledby="h-att">
      <div class="card-h"><h2 id="h-att">เหตุการณ์ที่ต้องดู</h2>${OPEN.length ? `<a class="act" href="#/incidents">ทั้งหมด ${OPEN.length} ${ic("chevron-right", "sm")}</a>` : ""}</div>
      <div class="card-b stack">
        ${attention}
        <div class="small muted">เหตุการณ์ล่าสุด</div>
        ${recent.length ? `<ul class="g-recent">${recent.map((i) => `<li><a href="#/incidents/${i.id}"><span class="dot" style="background:${EVC[i.level]}"></span><span>${esc(title(i))}</span><time class="small muted">${fDay(i.started_at)} ${fHM(i.started_at)}</time></a></li>`).join("")}</ul>` : `<p class="small muted">ยังไม่มีเหตุการณ์อื่น</p>`}
      </div>
    </section>

    <section class="card g-chart" aria-labelledby="h-chart">
      <div class="card-h"><h2 id="h-chart">การตรวจจับรายชั่วโมง</h2><span class="act small muted">วันนี้ · ${hours.reduce((a, b) => a + b, 0)} เรื่อง</span></div>
      <div class="card-b"><svg class="chart" viewBox="0 0 640 134" role="img" aria-label="จำนวนเหตุการณ์แต่ละชั่วโมงของวันนี้ แท่งสีเขียวคือชั่วโมงปัจจุบัน">${bars}</svg></div>
    </section>

    <section class="card sensors-panel g-dev" aria-labelledby="h-plan">
      <div class="card-h"><h2 id="h-plan">อุปกรณ์เตือนภัย</h2><span class="act small ${S.esp32_online ? "muted" : ""}" style="${S.esp32_online ? "" : "color:var(--amber)"}">ตู้ควบคุม${S.esp32_online ? "ออนไลน์" : "ขาดการติดต่อ"}</span></div>
      <div class="card-b">
        <ul class="sensors">
          ${alertDevices().map(([cls, name, txt]) => {
            const icon = name.includes("LED") ? "lightbulb" : name.includes("ไซเรน") ? "siren" : name.includes("ตู้ควบคุม") ? "server" : "video";
            return `<li><span class="device-icon ${cls}">${ic(icon)}<i class="sd ${cls}"></i></span><div class="sensor-copy"><b>${name}</b><span class="${cls === "alert" ? "sensor-state-alert" : ""}">${txt}</span></div></li>`;
          }).join("")}
        </ul>
      </div>
    </section>

    <section class="card g-stats" aria-label="ตัวเลขวันนี้">
      <div><div class="l">เหตุการณ์วันนี้</div><div class="v num">${t.incidents}</div><div class="small muted">ผู้บุกรุก ${t.intruders}</div></div>
      <div><div class="l">กล้องออนไลน์</div><div class="v num">${camOn.filter(Boolean).length}/${camOn.length || 1}</div><div class="small muted">${S.camera_online ? "กล้องหน้าบ้านปกติ" : "กล้องหน้าบ้านหลุด"}</div></div>
      <div><div class="l">LINE เดือนนี้</div><div class="v num">${S.line_quota.used}/${S.line_quota.limit}</div><div class="small muted"><a href="#/settings/notify">รอบใหม่ใน ${daysToQuotaReset()} วัน</a></div></div>
      <div><div class="l">แจ้งเตือนเฉลี่ย</div><div class="v num">${t.avg_latency_s ?? "–"}<small>วิ</small></div><div class="small muted">แจ้งผิด ${t.false_alarms} ครั้ง</div></div>
    </section>

    <section class="card g-vlmc" aria-labelledby="h-vlm">
      <div class="card-h"><h2 id="h-vlm">คำอธิบายจาก VLM</h2><span class="act small muted">Qwen3-VL</span></div>
      <div class="card-b g-vlm-b">${vlm}</div>
    </section>
  </div>`;
}
/* โครงเดิมก่อนย้ายตามแบบร่าง (เก็บไว้เทียบ ไม่ได้เรียกใช้) */
function classicDashboard(front, m, modeNote, pending) {
  const t = S.today;
  return `
  <div class="dash">
    <div class="stack dashboard-view">
      <section class="card camera-panel" aria-labelledby="h-camera">
        <div class="card-h"><h2 id="h-camera">${esc(front?.name || "กล้องหน้าบ้าน")}</h2><a class="act" href="#/cameras">ดูกล้องทั้งหมด ${ic("chevron-right", "sm")}</a></div>
        ${feed(front)}
        <div class="camera-caption"><span>${front?.source_type === "sample" ? "วิดีโอตัวอย่างสำหรับทดสอบ" : front?.source_type === "go2rtc" ? "ยังไม่ได้เชื่อมต่อวิดีโอจริง" : "ภาพจำลองสำหรับสาธิตระบบ"}</span><a href="#/health">${ic("heart-pulse", "sm")}ตรวจการเชื่อมต่อ</a></div>
      </section>
      <details class="card today-wrap" id="today-stats" ${STATS_OPEN ? "open" : ""}>
        <summary><span>สถิติวันนี้</span><span class="small muted">${t.incidents} เหตุการณ์${t.intruders ? ` · ผู้บุกรุก ${t.intruders}` : ""}</span></summary>
        <div class="today" aria-label="สถิติวันนี้">
          <div><div class="v num">${t.incidents}</div><div class="l">เหตุการณ์วันนี้</div></div>
          <div><div class="v num"${OPEN.some((i) => i.level === "INTRUDER" && i.status !== "closed") ? ' style="color:var(--red)"' : ""}>${t.intruders}</div><div class="l">ผู้บุกรุก</div></div>
          <div><div class="v num">${t.false_alarms}</div><div class="l">แจ้งเตือนผิด</div></div>
          <div><div class="v num">${t.avg_latency_s ?? "–"}<small>วินาที</small></div><div class="l">เวลาแจ้งเตือนเฉลี่ย</div></div>
        </div>
        <a class="today-more" href="#/summary">ดูสรุปผลทั้งหมด ${ic("chevron-right", "sm")}</a>
      </details>
    </div>
    <div class="stack dashboard-controls">
      <section class="card mode-panel" aria-labelledby="h-mode">
        <div class="card-h"><h2 id="h-mode">โหมดการทำงาน</h2>${S.spotlight ? `<span class="act chip lv-SUSPICIOUS">ไฟ LED กล้องเปิด</span>` : ""}</div>
        <div class="card-b stack">
          <div class="seg" role="group" aria-label="เลือกโหมด">
            ${Object.entries(MODES).map(([k, v]) => `<button type="button" data-mode="${k}" aria-pressed="${S.mode === k}" ${ME.role === "viewer" ? "disabled" : ""}>${ic(v.icon)}${v.th}</button>`).join("")}
          </div>
          <p class="mode-help"><b>ขณะนี้: ${m.th}</b><br>${modeNote}${S.mode === "home" ? "<br>อยู่บ้าน: บันทึกเหตุ แจ้งเฉพาะผู้บุกรุก ไม่เปิดไซเรน" : "<br>ไม่อยู่บ้าน: แจ้งเหตุน่าสงสัยและผู้บุกรุก ไซเรนดังหลังนับถอยหลัง 30 วินาที<br>เปลี่ยนเป็นอยู่บ้านต้องยืนยันด้วย PIN"}</p>
        </div>
      </section>
      <section class="card sensors-panel" aria-labelledby="h-plan">
        <div class="card-h"><h2 id="h-plan">อุปกรณ์เตือนภัย</h2><span class="act small ${S.esp32_online ? "muted" : ""}" style="${S.esp32_online ? "" : "color:var(--amber)"}">ตู้ควบคุม${S.esp32_online ? "ออนไลน์" : "ขาดการติดต่อ"}</span></div>
        <div class="card-b">
          <ul class="sensors">
            ${alertDevices().map(([cls, name, txt]) => {
              const icon = name.includes("LED") ? "lightbulb" : name.includes("ไซเรน") ? "siren" : name.includes("ตู้ควบคุม") ? "server" : "video";
              return `<li><span class="device-icon ${cls}">${ic(icon)}<i class="sd ${cls}"></i></span><div class="sensor-copy"><b>${name}</b><span class="${cls === "alert" ? "sensor-state-alert" : ""}">${txt}</span></div></li>`;
            }).join("")}
          </ul>
        </div>
      </section>
      <section class="notification-summary" aria-label="การแจ้งเตือน LINE">
        <div class="row"><b>การแจ้งเตือน</b><a href="#/settings/notify">ตั้งค่า ${ic("chevron-right", "sm")}</a></div>
        ${quotaBar(S.line_quota)}
        <p class="small muted" style="margin-top:8px">เริ่มรอบใหม่ใน ${daysToQuotaReset()} วัน</p>
      </section>
    </div>
  </div>`;
}
/* ตอบคำถามแรกของเจ้าของบ้าน: ตอนนี้บ้านเป็นยังไง (แสดงเมื่อไม่มีเหตุค้าง ถ้ามีเหตุค้าง รายการเหตุจะอยู่บนสุดแทน) */
function nowCard() {
  const vision = S.cameras_online ? Object.values(S.cameras_online).some(Boolean) : S.camera_online;
  const off = S.mode === "home", unknown = isUnknown();
  const [tone, icn, head] = unknown ? ["warn", "shield-alert", "ไม่ทราบสถานะล่าสุด"]
    : off ? ["idle", "house", "อยู่บ้าน · ไม่ได้เปิดไซเรน"]
    : S.status === "armed" ? ["ok", "shield-check", "บ้านปลอดภัย · กำลังเฝ้าระวัง"]
    : S.status === "partial" ? ["warn", "shield-alert", "เฝ้าได้บางส่วน"] : ["alert", "shield-x", "ไม่ได้เฝ้าระวัง"];
  const facts = [
    vision ? "กล้องส่งภาพปกติ" : "กล้องขาดการเชื่อมต่อ",
    S.esp32_online ? "ไซเรนภายนอกพร้อม" : "ตู้ควบคุมขาดการติดต่อ",
  ].filter(Boolean);
  const last = LAST_INC ? `เหตุล่าสุด <a href="#/incidents/${LAST_INC.id}">${esc(title(LAST_INC))}</a> ${fDay(LAST_INC.started_at)} ${fHM(LAST_INC.started_at)} · ${ST[LAST_INC.status]}` : "ไม่มีเหตุการณ์ใน 30 วันที่ผ่านมา";
  return `<section class="now-card now-${tone}" aria-live="polite" aria-label="สถานะตอนนี้">
    <span class="now-icon">${ic(icn, "lg")}</span>
    <div class="now-copy"><h2>${head}</h2><p>${facts.map(esc).join(" · ")}</p><p class="now-last">${last}</p></div>
  </section>`;
}
const incRow = (i) => `<li><a class="inc" href="#/incidents/${i.id}">${thumb(i)}
  <div><div class="row" style="gap:8px;flex-wrap:wrap">${lvChip(i.level)}<span class="t">${esc(title(i))}</span></div>
  <div class="m"><span>${sourceLabel(i.source)}</span><time>${fDay(i.started_at)} ${fT(i.started_at)}</time><span>${i.event_count} เหตุย่อย</span><span>${ST[i.status]}</span>${i.is_test ? `<span class="tag test">${ic("flask", "sm")}ฉากทดสอบ</span>` : ""}</div></div>
  <span class="go btn">ดู ${ic("chevron-right", "sm")}</span></a></li>`;

/* แผ่นตัวเลขแบบกระจก (ตามแบบร่าง Summary / Health / Notifications) · [ป้าย, ค่า, คำอธิบาย, โทน] */
const gTiles = (items) => `<div class="g-tiles">${items.map(([l, v, sub, tone]) => `<div class="card g-tile ${tone ? "t-" + tone : ""}"><div class="l">${l}</div><div class="v num">${v}</div>${sub ? `<div class="small muted">${sub}</div>` : ""}</div>`).join("")}</div>`;
let PREVIEW = null;
function pageIncidents() {
  const fb = (key, val, label) => `<button class="fbtn" type="button" data-f="${key}" data-v="${val}" aria-pressed="${String(F[key]) === String(val)}">${label}</button>`;
  const sel = PREVIEW && LIST.find((i) => i.id === PREVIEW.id) ? PREVIEW : null, canAct = ME.role !== "viewer";
  const tone = (lv) => (lv === "INTRUDER" ? "red" : lv === "SUSPICIOUS" ? "amber" : lv === "FAIL_SAFE" ? "purple" : "grey");
  const vlmEv = sel && [...(sel.events || [])].reverse().find((e) => e.vlm_text);
  const preview = sel ? `<section class="card g-prev" aria-labelledby="h-prev">
      <div class="card-h"><h2 id="h-prev">${esc(title(sel))}</h2>${lvChip(sel.level)}</div>
      <div class="card-b stack">
        ${thumb(sel)}
        <div class="small muted">${fDay(sel.started_at)} ${fT(sel.started_at)} · ${esc(SRC[sel.source] || sel.source)} · ${ST[sel.status]} · ${sel.event_count} เหตุย่อย${sel.is_test ? " · ฉากทดสอบ" : ""}</div>
        ${vlmEv ? `<div class="g-note"><b>คำอธิบายจาก VLM</b><p>${esc(vlmEv.vlm_text)}</p></div>` : `<div class="g-note"><b>คำอธิบายจาก VLM</b><p class="muted">ไม่มีผล VLM ในเหตุนี้</p></div>`}
        <div class="row" style="gap:8px;flex-wrap:wrap">
          ${canAct && sel.status === "open" ? `<button class="btn primary" type="button" data-ack-id="${sel.id}">${ic("check", "sm")}รับทราบเหตุการณ์</button>` : ""}
          <a class="btn" href="#/incidents/${sel.id}">${ic("eye", "sm")}ดูหลักฐานและไทม์ไลน์</a>
        </div>
      </div></section>` : `<section class="card g-prev"><div class="card-b"><p class="muted">เลือกเหตุการณ์ทางซ้ายเพื่อดูรายละเอียด</p></div></section>`;
  const glassList = LIST.length ? `<div class="g-events">
    <section class="card g-evlist" aria-label="รายการเหตุการณ์"><ul>${LIST.map((i) => `<li><a class="g-ev g-${tone(i.level)}${sel && sel.id === i.id ? " on" : ""}" href="#/incidents/${i.id}" data-preview="${i.id}">
      <div><b>${esc(title(i))}</b><div class="small muted">${fDay(i.started_at)} ${fHM(i.started_at)} · ${ST[i.status]}${i.is_test ? " · ทดสอบ" : ""}</div></div>${lvChip(i.level)}</a></li>`).join("")}</ul></section>
    ${preview}</div>` : "";
  return `${gTiles([["เหตุการณ์ตามตัวกรอง", LIST.length, `${F.days === 1 ? "วันนี้" : F.days + " วัน"}`], ["ยังไม่ปิด", LIST.filter((i) => i.status !== "closed").length, "ต้องตรวจสอบ", LIST.some((i) => i.status === "open" && i.level === "INTRUDER") ? "red" : ""], ["ผู้บุกรุก", LIST.filter((i) => i.level === "INTRUDER").length, "ปีนหรือข้ามรั้ว"], ["ระบบขัดข้อง", LIST.filter((i) => i.level === "FAIL_SAFE").length, "กล้องหลุด / ถูกบัง"]])}
  ${pageIncidentsTable(fb, glassList)}`;
}
function pageIncidentsTable(fb, glassList) {
  return `
  <div class="filters" role="toolbar" aria-label="ตัวกรอง">
    ${fb("level", "", "ทุกระดับ")}${["SUSPICIOUS", "INTRUDER", "FAIL_SAFE"].map((k) => fb("level", k, LV[k].th)).join("")}
    <span class="fsep"></span>${fb("status", "", "ทุกสถานะ")}${fb("status", "open", "ยังไม่ปิด")}${fb("status", "closed", "ปิดแล้ว")}
    <span class="fsep"></span>${fb("days", 1, "วันนี้")}${fb("days", 7, "7 วัน")}${fb("days", 30, "30 วัน")}
    ${ME.role === "owner" ? `<a class="btn" href="${API}/reports/export.csv?days=${F.days}" style="margin-left:auto">${ic("download")}ส่งออก CSV</a>` : ""}
  </div>
  ${glassList}
  <details class="card g-table" ${LIST.length ? "" : "open"}><summary>ดูแบบตาราง · ผลตรวจของเจ้าของบ้าน</summary>
    ${LIST.length ? `<div class="tbl-wrap"><table class="tbl">
      <thead><tr><th>ภาพ</th><th>เรื่อง</th><th>ระดับ</th><th class="hide-m">แหล่ง</th><th>เริ่ม</th><th class="hide-m">เหตุย่อย</th><th>สถานะ</th><th class="hide-m">ผลตรวจของเจ้าของบ้าน</th></tr></thead>
      <tbody>${LIST.map((i) => `<tr>
        <td>${thumb(i)}</td>
        <td><a class="t" href="#/incidents/${i.id}" style="color:inherit;text-decoration:none">${esc(title(i))}</a><div class="small muted mono">#${i.id}${i.is_test ? ` <span class="tag test">${ic("flask", "sm")}ฉากทดสอบ</span>` : ""}</div></td>
        <td>${lvChip(i.level)}</td><td class="hide-m">${sourceLabel(i.source)}</td>
        <td class="num" style="white-space:nowrap">${fDay(i.started_at)}<br><span class="muted">${fT(i.started_at)}</span></td>
        <td class="hide-m num">${i.event_count}</td><td class="nowrap">${stTxt(i.status)}</td>
        <td class="hide-m">${i.verdict ? VERDICT[i.verdict] + (i.verdict_reason ? ` · ${REASON[i.verdict_reason]}` : "") : i.resolution === "known_person" ? "ผู้อยู่อาศัย" : `<span class="muted">รอติดป้าย</span>`}</td></tr>`).join("")}</tbody>
    </table></div>` : `<div class="empty empty-art-state"><img src="assets/empty-safe.webp" alt=""><span>ไม่มีเหตุการณ์ตามตัวกรองนี้</span></div>`}
    <div class="card-b small muted" style="border-top:1px solid var(--line)">แสดง ${LIST.length} เรื่อง · เหตุระดับปกติไม่สร้างเรื่องในรายการนี้ (นับไว้ในหน้าสรุปผล)</div>
  </details>`;
}

const EVC = { SUSPICIOUS: "var(--amber)", INTRUDER: "var(--red)", FAIL_SAFE: "var(--purple)", NORMAL: "var(--grey)" };
function pageDetail() {
  const i = DETAIL; if (!i) return `<div class="loading">กำลังโหลด…</div>`;
  const evs = i.events || [], vlmEv = [...evs].reverse().find((e) => e.vlm_text), ruleEv = [...evs].reverse().find((e) => e.policy_rule && e.level === i.level) || [...evs].reverse().find((e) => e.policy_rule);
  const canAct = ME.role !== "viewer";
  const acts = [
    ...i.alarms.map((a) => [a.action === "siren_on" ? "alert" : a.action === "light_on" ? "warn" : "idle",
      { siren_on: "ไซเรนภายนอกเปิด", siren_off: a.source === "user" ? "ปิดไซเรนโดยผู้ใช้ (ใส่ PIN)" : "ไซเรนดับเอง/ปิดโดยระบบ", light_on: "เปิดไฟ LED ในตัวกล้อง",
        siren_pending: "เริ่มนับถอยหลังไซเรน 30 วินาที", vlm_timeout: "VLM ไม่ตอบในเวลาที่กำหนด",
        siren_cancel: a.source === "vlm" ? "ยกเลิกไซเรน: VLM ว่าไม่ใช่การบุกรุก" : a.source === "mode" ? "ยกเลิกไซเรน: เปลี่ยนเป็นโหมดอยู่บ้าน" : "ยกเลิกไซเรนโดยผู้ใช้ (ใส่ PIN)" }[a.action] || a.action, a.at]),
    ...i.notifications.map((n) => [n.status === "failed" ? "alert" : n.status === "skipped" ? "idle" : "ok",
      `LINE · ${n.status === "skipped" ? "ไม่ส่ง: " + (n.error || "") : n.status === "sent" ? `ส่งถึง ${n.recipients} คน` : n.status === "dry_run" ? "จำลองการส่ง (ยังไม่ใส่ token)" : "ส่งไม่สำเร็จ: " + (n.error || "")}${n.latency_ms != null ? ` · ${(n.latency_ms / 1000).toFixed(1)} วินาทีหลังตรวจพบ` : ""}`, n.sent_at]),
  ].sort((a, b) => Date.parse(a[2]) - Date.parse(b[2]));
  return `
  <div class="row" style="flex-wrap:wrap;gap:10px">${lvChip(i.level)}${stTxt(i.status)}<span class="small muted mono">#${i.id}</span>${i.is_test ? `<span class="tag test">${ic("flask", "sm")}ฉากทดสอบ</span>` : ""}</div>
  <div class="row" style="flex-wrap:wrap;gap:12px;margin-top:-8px">
    <h1 style="flex:1;min-width:240px">${esc(title(i))}</h1>
    ${canAct && i.status === "open" ? `<button class="btn primary" type="button" data-ack>${ic("check")}รับทราบ</button>` : ""}
    ${canAct && i.status !== "closed" ? `<button class="btn" type="button" data-resolve>ปิดเรื่อง</button>` : ""}
  </div>
  <div class="detail">
    <div class="stack">
      <div class="card" style="overflow:hidden">
        ${i.behavior === "camera_blocked" || evs.some((e) => e.behavior === "camera_blocked") ? `<div class="blocked-art-state"><img src="assets/empty-camera-obstructed.webp" alt=""><div><b>มีสิ่งบดบังหน้ากล้อง</b><br><span class="small muted">ระบบตรวจพบภาพมืดหรือภาพเปลี่ยนแปลงน้อยผิดปกติ</span></div></div>`
          : i.camera_id && i.level !== "FAIL_SAFE" ? cam({ det: { bbox: i.bbox, level: i.level === "INTRUDER" ? "INTRUDER" : "SUSPICIOUS", confidence: evs.find((e) => e.bbox)?.confidence }, big: false, still: true,
          at: [...evs].reverse().find((e) => e.bbox)?.ts || i.started_at })
          : `<div class="noimg-big">${ic("image-off", "lg")}<div><b>${i.level === "FAIL_SAFE" ? "เหตุจากระบบ ไม่มีภาพ" : "ไม่มีภาพยืนยัน"}</b><br><span class="small">${i.level === "FAIL_SAFE" ? "ดูรายละเอียดในหน้าสุขภาพระบบ" : "เหตุนี้ไม่มีภาพจากกล้องให้แสดง"}</span></div></div>`}
        <div class="card-b small muted" style="border-top:1px solid var(--line);padding-block:10px">${i.behavior === "camera_blocked" || evs.some((e) => e.behavior === "camera_blocked") ? "ภาพประกอบสถานะกล้องขณะระบบตรวจพบสิ่งบดบัง" : i.camera_id ? "ภาพหลักฐานและคลิปจะมาจาก pipeline เมื่อต่อกล้องจริง (ตอนนี้เป็นภาพตัวอย่าง + กรอบตรวจจับจริงจาก event)" : "ไม่มีกล้องที่จุดนี้"}</div>
      </div>
      <section class="card">
        <div class="card-h"><h2>ไทม์ไลน์</h2><span class="act small muted">${evs.length} เหตุย่อย</span></div>
        <div class="card-b"><ul class="timeline">
          ${evs.map((e) => `<li><time class="tm">${fT(e.ts)}</time><span class="dot" style="background:${EVC[e.level]}"></span><div><b>${esc(BEH[e.behavior] || e.behavior)}</b><div class="small muted">${[e.confidence != null ? `ความมั่นใจ ${e.confidence.toFixed(2)}` : "", e.track_id != null ? `track ${e.track_id}` : "", e.actions ? e.actions.filter((a) => a !== "spotlight_on").map((a) => ({ siren_on: "เปิดไซเรน", light_on: "เปิดไฟ LED กล้อง" }[a])).filter(Boolean).join(", ") : "", e.vlm_latency_ms ? `VLM ${(e.vlm_latency_ms / 1000).toFixed(1)} วินาที` : ""].filter(Boolean).join(" · ")}</div></div></li>`).join("")}
        </ul></div>
      </section>
    </div>
    <div class="stack">
      <section class="card">
        <div class="card-h"><h2>ผลจากแบบจำลองภาษาภาพ</h2><span class="act small muted">Qwen3-VL-4B</span></div>
        <div class="card-b stack">${vlmEv ? `<p class="vlm">${esc(vlmEv.vlm_text)}</p><dl class="kv"><dt>พฤติกรรม</dt><dd>${esc(vlmEv.vlm_label || "–")}</dd><dt>ใช้เวลา</dt><dd>${vlmEv.vlm_latency_ms ? (vlmEv.vlm_latency_ms / 1000).toFixed(1) + " วินาที" : "–"}</dd></dl><p class="note">${ic("info", "sm")}ใช้ประกอบการตัดสินเท่านั้น</p>`
          : `<p class="muted">${i.camera_id ? "ยังไม่มีผล หรือเหตุนี้ไม่ได้ส่งให้แบบจำลองวิเคราะห์" : "ไม่มีภาพจึงไม่ได้ส่งให้แบบจำลองวิเคราะห์"}</p>`}</div>
      </section>
      ${ruleEv ? `<section class="card"><div class="card-h"><h2>ทำไมระบบตัดสินแบบนี้</h2></div><div class="card-b"><div class="rule">${esc(ruleEv.policy_rule)}</div></div></section>` : ""}
      ${acts.length ? `<section class="card"><div class="card-h"><h2>สิ่งที่ระบบทำ</h2></div><div class="card-b"><ul class="sensors">${acts.map((a) => `<li><span class="sd ${a[0]}"></span><span>${esc(a[1])}</span><time class="small muted">${fT(a[2])}</time></li>`).join("")}</ul></div></section>` : ""}
      ${canAct ? `<section class="card">
        <div class="card-h"><h2>เหตุการณ์นี้เป็นเหตุจริงไหม</h2></div>
        <div class="card-b stack">
          <div class="row"><button class="btn ${i.verdict === "true_positive" ? "primary" : ""}" type="button" style="flex:1" data-verdict="true_positive">${ic("check")}เหตุจริง</button><button class="btn ${i.verdict === "false_positive" ? "primary" : ""}" type="button" style="flex:1" data-verdict="false_positive">${ic("x")}แจ้งเตือนผิด</button></div>
          <div><p class="small muted" style="margin-bottom:8px">ถ้าแจ้งเตือนผิด สาเหตุคือ</p>
          <div class="reasons">${Object.entries(REASON).map(([k, v]) => `<button class="fbtn" type="button" data-reason="${k}" aria-pressed="${i.verdict_reason === k}">${v}</button>`).join("")}</div></div>
          <p class="note">${ic("info", "sm")}<span>ผลที่ติดป้ายใช้คำนวณ Precision และการแจ้งเตือนผิดต่อวันในบทที่ 4${i.verdict ? ` · ติดป้ายแล้ว: <b>${VERDICT[i.verdict]}${i.verdict_reason ? ` (${REASON[i.verdict_reason]})` : ""}</b>` : ""}</span></p>
        </div></section>` : ""}
    </div>
  </div>`;
}

function pageSummary() {
  const s = SUMMARY; if (!s) return `<div class="loading">กำลังโหลด…</div>`;
  const n = (ch, st) => s.notifications.filter((x) => x.channel === ch && (!st || st.includes(x.status))).reduce((a, x) => a + x.count, 0);
  const behColor = (b) => (["fence_cross", "climbing"].includes(b) ? "var(--red)" : ["camera_offline", "camera_blocked", "pipeline_down", "vlm_down", "device_offline", "disk_low"].includes(b) ? "var(--purple)" : "var(--amber)");
  const sum = (k) => s.days.reduce((a, d) => a + d[k], 0), total = sum("SUSPICIOUS") + sum("INTRUDER") + sum("FAIL_SAFE");
  const sent = n("line", ["sent", "dry_run"]), tried = sent + n("line", ["failed"]);
  return `
  ${gTiles([["เหตุการณ์ทั้งหมด", total, "7 วันที่ผ่านมา"], ["ผู้บุกรุก", sum("INTRUDER"), "ปีนหรือข้ามรั้ว", sum("INTRUDER") ? "red" : ""],
    ["ส่ง LINE สำเร็จ", tried ? `${Math.round((sent / tried) * 100)}%` : "–", `${sent} จาก ${tried} ข้อความ`], ["ระบบขัดข้อง", sum("FAIL_SAFE"), "กล้องหลุด / ถูกบัง", sum("FAIL_SAFE") ? "purple" : ""]])}
  <section class="card g-types"><div class="card-h"><h2>เหตุการณ์ตามระดับ</h2><span class="act small muted">ระดับปกติบันทึกไว้ ${s.normal_events} ครั้ง ไม่สร้างเรื่อง</span></div>
    <div class="card-b"><ul class="g-rows">${[["SUSPICIOUS", "น่าสงสัย · วนเวียน, หมวก/ปิดหน้า"], ["INTRUDER", "ผู้บุกรุก · ปีน/ข้ามรั้ว"], ["FAIL_SAFE", "ระบบขัดข้อง · กล้องหลุด/ถูกบัง"]].map(([k, t]) => `<li><span>${t}</span>${lvChip(k).replace(LV[k].th, String(sum(k)))}</li>`).join("")}</ul></div></section>
  <div class="filters"><span class="small muted">7 วันล่าสุด · ข้อมูลจากฐานข้อมูลจริง${S.demo ? " (มีข้อมูลสาธิตย้อนหลัง)" : ""}</span></div>
  <div class="grid-2">
    <section class="card"><div class="card-h"><h2>เหตุการณ์ต่อวัน</h2><span class="act small muted">รวม ${s.days.reduce((a, d) => a + d.SUSPICIOUS + d.INTRUDER + d.FAIL_SAFE, 0)} เรื่อง</span></div>
      <div class="card-b stack">${stackedBars(s.days)}<div class="legend"><span><i style="background:var(--amber)"></i>น่าสงสัย</span><span><i style="background:var(--red)"></i>ผู้บุกรุก</span><span><i style="background:var(--purple)"></i>ระบบขัดข้อง</span></div></div></section>
    <section class="card"><div class="card-h"><h2>ช่วงเวลาที่เกิดเหตุ</h2><span class="act small muted">วัน × ชั่วโมง</span></div>
      <div class="card-b stack">${heat(s.heat)}<div class="legend"><span><i style="background:var(--grey-tint)"></i>ไม่มี</span><span><i style="background:color-mix(in srgb,var(--ink) 50%,var(--surface))"></i>บ้าง</span><span><i style="background:color-mix(in srgb,var(--ink) 90%,var(--surface))"></i>มากที่สุด</span></div></div></section>
    <section class="card"><div class="card-h"><h2>พฤติกรรมที่พบ</h2><span class="act small muted">ระดับปกติ ${s.normal_events} ครั้ง</span></div>
      <div class="card-b">${hbars(s.behaviors.map(([b, c]) => [BEH[b] || b, c, behColor(b)]))}</div></section>
    <section class="card"><div class="card-h"><h2>การแจ้งเตือนที่ส่งออก</h2></div>
      <div class="card-b stack">${hbars([["LINE", n("line", ["sent", "dry_run"]), "var(--green)"], ["LINE ส่งไม่สำเร็จ", n("line", ["failed"]), "var(--red)"], ["ไม่ได้ส่ง (ตามเงื่อนไข)", n("line", ["skipped"]), "var(--muted)"]])}${quotaBar(s.line_quota)}</div></section>
  </div>`;
}

function pageReports() {
  const q = QUALITY || {}, pct = (v) => (v == null ? "ยังไม่มีข้อมูล" : `${Math.round(v * 100)}%`);
  const K = [
    ["Accuracy การจำแนกพฤติกรรม 4 แบบ", "ฉากทดสอบที่จำแนกถูก ÷ ฉากทดสอบทั้งหมด (เล่ม 1.3.4 ข้อ 3)", "เฉลี่ยทุกพฤติกรรม ≥ 80%", "ต้องมีตาราง test_runs (ขั้นถัดไป)", null],
    ["Precision ของการแจ้งเตือน", "เหตุจริง ÷ (เหตุจริง + แจ้งเตือนผิด)", "≥ 80%", `${pct(q.precision)} (${q.tp ?? 0}/${(q.tp ?? 0) + (q.fp ?? 0)})`, q.precision == null ? null : q.precision >= 0.8],
    ["แจ้งเตือนผิดต่อวัน", "นับจากป้ายที่เจ้าของบ้านติด", "≤ 2 ครั้ง/วัน", `${q.false_per_day ?? "–"} ครั้ง/วัน`, q.false_per_day == null ? null : q.false_per_day <= 2],
    ["เวลาแจ้งเตือน LINE (ส่งออก)", "t_notified − t_detect รวมเวลารอ VLM", "≤ 15 วิ (ยังไม่ลงเล่ม)", q.latency_p95_s == null ? "ยังไม่มีข้อมูล" : `p50 ${q.latency_p50_s} วิ · p95 ${q.latency_p95_s} วิ`, q.latency_p95_s == null ? null : q.latency_p95_s <= 15],
    ["เวลาสั่งไซเรน", "ครบเวลาหน่วง 30 วิ → ESP32 ack", "≤ 2 วิ (ยังไม่ลงเล่ม)", "รอ MQTT + ESP32 จริง", null],
    ["ความเร็วตัวตรวจจับ", "TensorRT ขณะรันพร้อม VLM", "≥ 15 FPS ต่อกล้อง", HEALTH?.components?.find((c) => c.component === "pipeline")?.metrics?.fps ? `${HEALTH.components.find((c) => c.component === "pipeline").metrics.fps} FPS (จาก heartbeat)` : "รอ pipeline จริง", null],
  ];
  return `
  ${protoNote(`ค่าในตารางคำนวณจากฐานข้อมูลจริงของระบบ ${S.demo ? "แต่ตอนนี้ข้อมูลมาจากโหมดสาธิตและตัวจำลอง ไม่ใช่การติดตั้งจริง" : ""} · เวลาแจ้งเตือนคือเวลาที่ส่งออก ไม่ใช่เวลาที่ข้อความถึงมือถือ`)}
  <section class="card">
    <div class="card-h"><h2>ตัวชี้วัดตามตารางที่ 3.20</h2><span class="act small muted">${q.labelled ?? 0} จาก ${q.total ?? 0} เรื่องติดป้ายแล้ว</span></div>
    <div class="tbl-wrap"><table class="tbl">
      <thead><tr><th>ตัวชี้วัด</th><th class="hide-m">วิธีวัด</th><th>ค่าเป้าหมาย</th><th>ผล 7 วัน</th><th>สถานะ</th></tr></thead>
      <tbody>${K.map((k) => `<tr><td class="t">${k[0]}</td><td class="hide-m muted">${k[1]}</td><td>${k[2]}</td><td class="num">${k[3]}</td><td>${k[4] === true ? `<span class="pass">${ic("circle-check", "sm")}ผ่าน</span>` : k[4] === false ? `<span class="chip lv-INTRUDER">${ic("x")}ยังไม่ผ่าน</span>` : `<span class="pending">${ic("clock", "sm")}รอข้อมูล</span>`}</td></tr>`).join("")}</tbody>
    </table></div>
  </section>
  ${ME.role === "owner" ? `<section class="card"><div class="card-h"><h2>ส่งออกรายงาน</h2></div>
    <form class="card-b stack" id="export-form">
      <div class="row" style="gap:12px;flex-wrap:wrap">
        <div class="field" style="flex:1;min-width:160px"><label for="r-days">ช่วงเวลา</label><select id="r-days" class="input"><option value="7">7 วันล่าสุด</option><option value="30">30 วันล่าสุด</option><option value="1">วันนี้</option></select></div>
        <div class="field" style="flex:1;min-width:160px"><label for="r-fmt">รูปแบบไฟล์</label><select id="r-fmt" class="input"><option>CSV (เปิดด้วย Excel)</option></select></div>
      </div>
      <label class="row small"><input type="checkbox" id="r-test" checked> รวมฉากทดสอบ</label>
      <button class="btn primary" type="submit">${ic("download")}ส่งออกรายงาน</button>
    </form></section>` : ""}`;
}

function pageHealth() {
  const h = HEALTH; if (!h) return `<div class="loading">กำลังโหลด…</div>`;
  const by = (n) => h.components.find((c) => c.component === n) || {};
  const met = (c) => { const m = c.metrics || {}; return [m.fps && `${m.fps} FPS`, m.latency_ms && `ตอบ ${(m.latency_ms / 1000).toFixed(1)} วินาที`, m.rssi && `สัญญาณ ${m.rssi} dBm`, m.used_pct && `ใช้ ${m.used_pct}%`, m.resolution && `${m.resolution} · ${m.codec || ""}`, m.model].filter(Boolean).join(" · ") || "–"; };
  const chip = (st) => st === "ok" ? `<span class="chip lv-OK">${ic("circle-check")}ปกติ</span>` : st === "unknown" ? `<span class="chip lv-NORMAL">${ic("clock")}ยังไม่เคยรายงาน</span>` : st === "degraded" ? `<span class="chip lv-SUSPICIOUS">${ic("shield-alert")}ช้ากว่าปกติ</span>` : `<span class="chip lv-INTRUDER">${ic("x")}ขาดการติดต่อ</span>`;
  const stale = (c, max) => (c.status === "ok" && c.age_s != null && c.age_s > max ? "down" : c.status);
  const row = (n, max) => { const c = by(n); return `<tr><td class="t">${COMP[n]}</td><td>${chip(stale(c, max))}</td><td class="num">${esc(met(c))}</td><td class="num muted">${c.age_s != null ? `${c.age_s} วินาทีที่แล้ว` : "–"}</td></tr>`; };
  const grp = (t, icon, rows, desc) => `<section class="card"><div class="card-h">${ic(icon)}<h2>${t}</h2><span class="act small muted">${desc}</span></div><div class="tbl-wrap"><table class="tbl"><thead><tr><th>ส่วนประกอบ</th><th>สถานะ</th><th>ค่าที่วัดได้</th><th>เห็นล่าสุด</th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
  const ext = (name, ok, txt) => `<tr><td class="t">${name}</td><td>${ok ? `<span class="chip lv-OK">${ic("circle-check")}พร้อม</span>` : `<span class="chip lv-NORMAL">${ic("info")}ยังไม่ตั้งค่า</span>`}</td><td colspan="2">${txt}</td></tr>`;
  const st = (n, max) => stale(by(n), max), okTxt = (x) => (x === "ok" ? "ปกติ" : x === "unknown" ? "ยังไม่เคยรายงาน" : x === "degraded" ? "ช้ากว่าปกติ" : "ขาดการติดต่อ");
  const tile = (name, x, sub) => [name, okTxt(x), sub, x === "ok" ? "ok" : x === "unknown" ? "" : x === "degraded" ? "amber" : "red"];
  const cam = by("cam:front");
  return `${gTiles([tile("กล้องหน้าบ้าน", st("cam:front", 30), cam.age_s != null ? `ล่าสุด ${cam.age_s} วินาทีที่แล้ว` : "รอสัญญาณ"),
      tile("ตัวตรวจจับ + VLM", st("pipeline", 30) === "ok" && st("vlm", 60) === "ok" ? "ok" : st("pipeline", 30) === "ok" ? "degraded" : st("pipeline", 30), "YOLO + Qwen3-VL"),
      tile("ตู้ควบคุมไซเรน", st("esp32", 15), h.siren_box_ok ? "ไซเรนภายนอกพร้อม" : "ใช้ไซเรนกล้องสำรอง"),
      ["LINE", h.line_configured ? "พร้อมส่ง" : "จำลอง", `โควตา ${h.line_quota.used}/${h.line_quota.limit}`, h.line_configured ? "ok" : ""]])}
  <div class="grid-2">
    ${grp("ทางภาพ", "video", row("cam:front", 30) + row("pipeline", 30) + row("vlm", 60), h.vision_ok ? "ใช้ได้" : "ใช้ไม่ได้")}
    ${grp("ตู้ควบคุมไซเรน", "radio", row("esp32", 15), h.siren_box_ok ? "ใช้ได้" : "ใช้ไม่ได้")}
    ${grp("เครื่องแม่ข่าย", "server", row("disk", 120) + row("db", 120), "")}
    <section class="card"><div class="card-h">${ic("globe")}<h2>การแจ้งเตือนออกนอกบ้าน</h2></div><div class="tbl-wrap"><table class="tbl"><tbody>
      ${ext("LINE Messaging API", h.line_configured, `โควตา ${h.line_quota.used} / ${h.line_quota.limit}${h.line_configured ? "" : " · ตอนนี้จำลองการส่ง"}`)}    </tbody></table></div></section>
  </div>
  ${S.demo ? protoNote("โหมดสาธิต: heartbeat มาจากอุปกรณ์จำลองในเครื่องแม่ข่าย ระบบจริงอุปกรณ์จะส่งมาเอง") : ""}`;
}

function pageLogin(errMsg = "") {
  return `<div class="login">
    <div class="login-brand">
      <div class="row">${ic("shield-check", "lg")}<b style="font-size:18px">${APP.name}</b></div>
      <div class="stack"><h1>ดูแลบ้านได้<br>จากหน้าจอเดียว</h1><p>ตรวจสถานะการเฝ้า ดูภาพกล้องหน้าบ้าน และทบทวนเหตุการณ์ที่ระบบตรวจพบ</p></div>
      <div class="mascot-slot" aria-hidden="true"></div>
      <p class="small" style="opacity:.85">ต้นแบบระบบ · โครงงานปริญญานิพนธ์<span class="photo-credit"> · ภาพ: <a href="https://unsplash.com/photos/4ojhpgKpS68" target="_blank" rel="noreferrer">Pixasquare / Unsplash</a></span></p>
    </div>
    <div class="login-form">
      <form id="login-form">
        <h1>เข้าสู่ระบบ</h1>
        <div class="field"><label for="u">ชื่อผู้ใช้</label><input id="u" class="input" autocomplete="username" required></div>
        <div class="field"><label for="pw">รหัสผ่าน</label><input id="pw" class="input" type="password" autocomplete="current-password" required></div>
        <p class="err-msg" role="alert">${esc(errMsg)}</p>
        <button class="btn primary" type="submit">${ic("log-in")}เข้าสู่ระบบ</button>
        <p class="small muted">ลืมรหัสผ่าน ให้เจ้าของบ้านรีเซ็ตที่เครื่องแม่ข่าย</p>
      </form>
      ${DEMO_ACCOUNTS?.length ? `<section class="demo-accounts" aria-label="บัญชีสาธิต">
        <h2>บัญชีสาธิต <span>กดเพื่อกรอกให้</span></h2>
        ${DEMO_ACCOUNTS.map((a) => `<button type="button" data-demo-user="${esc(a.username)}" data-demo-pass="${esc(a.password)}">
          <b>${esc(a.role)}</b><span class="mono">${esc(a.username)} / ${esc(a.password)}</span><span class="mono">PIN ${esc(a.pin)}</span></button>`).join("")}
      </section>` : ""}
    </div></div>`;
}

/* ---------- เปลือกแอป ---------- */
const NAV = [["#/", "แดชบอร์ด", "layout-dashboard"], ["#/cameras", "กล้อง", "video"], ["#/incidents", "เหตุการณ์", "siren"], ["#/summary", "สรุปผล", "chart"], ["#/reports", "รายงาน", "file-text"], ["#/health", "สุขภาพระบบ", "heart-pulse"], ["#/settings/zones", "ตั้งค่า", "settings"]];
const TITLES = { "": "แดชบอร์ด", cameras: "กล้อง", incidents: "เหตุการณ์", summary: "สรุปผล", reports: "รายงาน", health: "สุขภาพระบบ", settings: "ตั้งค่า" };
const route = () => location.hash.replace(/^#\/?/, "").split("/");

function isUnknown() { return !WS_OK || Date.now() - LAST_MSG > 12000; }
function statusBand() {
  if (!S) return `<header class="status s-unknown" id="band"><span class="s-icon">${ic("wifi-off", "lg")}</span><div class="s-text"><div class="s-title">กำลังเชื่อมต่อ…</div></div></header>`;
  if (isUnknown() && LAST_STATUS_AT) {
    return `<header class="status s-unknown" id="band" role="status"><span class="s-icon">${ic("wifi-off", "lg")}</span><div class="s-text"><div class="s-title">ไม่ทราบสถานะ</div><div class="s-detail">หน้าจอไม่ได้อัปเดตตั้งแต่ ${fT(new Date(LAST_STATUS_AT).toISOString())} กำลังเชื่อมต่อใหม่ ห้ามถือว่าระบบปกติ</div></div></header>`;
  }
  if (S.siren) {
    return `<header class="status s-siren" id="band" role="alert"><span class="s-icon">${ic("siren", "lg")}</span><div class="s-text"><div class="s-title">ไซเรนกำลังดัง · เหตุการณ์ #${S.siren.incident_id}</div><div class="s-detail">ไซเรนจะดับเองเมื่อครบ 3 นาที หรือปิดด้วย PIN</div></div><div class="s-right"><span>ดับเองใน <b class="num" data-siren-left>${mmss(secsLeft(S.siren.ends_at))}</b></span><a href="#/incidents/${S.siren.incident_id}" style="color:inherit;font-weight:600">ดูเหตุการณ์</a></div></header>`;
  }
  if (S.pending?.siren_deadline) {  // เล่ม 1.3.2 ข้อ 6: ไซเรนหน่วง 30 วินาที ยกเลิกได้
    const p = S.pending, link = p.incident_id ? ` · <a href="#/incidents/${p.incident_id}" style="color:inherit;font-weight:600">ดูเหตุการณ์</a>` : "";
    return `<header class="status s-partial" id="band" role="alert"><span class="s-icon">${ic("timer", "lg")}</span><div class="s-text"><div class="s-title">ตรวจพบผู้บุกรุก · ไซเรนจะดังใน <span class="s-count" data-pending-left>${mmss(secsLeft(p.siren_deadline))}</span></div><div class="s-detail">${VLM_STATE[p.vlm_state] || ""} · ไฟ LED กล้องเปิดแล้ว${link}</div></div><div class="s-right">${ME.role !== "viewer" ? `<button class="btn sm primary" type="button" data-cancel-siren>${ic("lock", "sm")}ยกเลิกไซเรน (ใส่ PIN)</button>` : ""}</div></header>`;
  }
  const s = STATUS[S.status], m = MODES[S.mode];
  return `<header class="status ${s.cls}" id="band" role="status"><span class="s-icon">${ic(s.icon, "lg")}</span>
    <div class="s-text"><div class="s-title">${s.title}${S.status !== "off" ? ` · โหมด${m.th}` : ""}</div><div class="s-detail">${esc(S.reason)}</div></div>
    <div class="s-right"><span class="row" style="gap:6px">${ic("clock", "sm")}อัปเดต <time data-clock>${fT(S.server_time)}</time></span>${S.next_change ? `<span>ตามตาราง ${fHM(S.next_change.at)} เปลี่ยนเป็น${MODES[S.next_change.mode].th}</span>` : ""}</div></header>`;
}

function render() {
  document.documentElement.dataset.theme = THEME;
  const [p, arg] = route(), root = document.getElementById("root");
  if (!ME || p === "login") { root.innerHTML = pageLogin(); bindLogin(); return; }
  if (!S) { root.innerHTML = `<div class="loading">กำลังโหลด…</div>`; return; }
  let body = "", t = TITLES[p || ""] ?? "แดชบอร์ด", crumb = "";
  if (!p) body = pageDashboard();
  else if (p === "incidents" && arg) { body = pageDetail(); crumb = `<a href="#/incidents">เหตุการณ์</a>${ic("chevron-right", "sm")}<span>#${esc(arg)}</span>`; t = ""; }
  else if (p === "incidents") body = pageIncidents();
  else if (p === "summary") body = pageSummary();
  else if (p === "reports") body = pageReports();
  else if (p === "health") body = pageHealth();
  else if (p === "cameras") body = pageCameras();
  else if (p === "settings") body = pageSettingsV2(arg);
  const isCur = (href) => (href === "#/" ? !p : !!p && href.startsWith("#/" + p));
  const descriptions = { "": "ภาพรวมการเฝ้าระวังและอุปกรณ์รอบบ้าน", cameras: "เลือกกล้องและรูปแบบการแสดงภาพ", incidents: "ตรวจสอบหลักฐานและจัดการเหตุการณ์", summary: "ดูแนวโน้มและสถิติการตรวจจับ", reports: "ทบทวนผลการทำงานและส่งออกรายงาน", health: "ตรวจการเชื่อมต่อของแต่ละส่วน", settings: "จัดการอุปกรณ์และการเฝ้าระวัง" };
  root.innerHTML = `
  <a class="skip-link" href="#content" data-skip>ข้ามไปเนื้อหา</a>
  <div class="app">
    <aside class="side" aria-label="เมนูหลัก">
      <div class="brand"><span class="brand-mark">${ic("shield-check")}</span><div><b>${APP.name}</b><span>${APP.sub}</span></div></div>
      ${S.demo ? `<span class="demo-tag" title="โหมดสาธิต">${ic("flask", "sm")}<span class="nav-t">โหมดสาธิต</span></span>` : ""}
      <nav class="nav">${NAV.map(([href, tt, icn]) => `<a href="${href}" title="${tt}" ${isCur(href) ? 'aria-current="page"' : ""}>${ic(icn)}<span class="nav-t">${tt}</span>${href === "#/incidents" && S.open_count ? `<span class="count">${S.open_count}</span>` : ""}</a>`).join("")}</nav>
      <div class="side-foot">
        <a href="#/settings/notify" title="ตั้งค่าการแจ้งเตือน">${ic("message")}<span class="nav-t">ตั้งค่าการแจ้งเตือน</span></a>
        <div class="mascot-slot" aria-hidden="true"></div>
      </div>
    </aside>
    <div class="main">
      ${statusBand()}
      <div class="topbar">${t ? `<div class="page-heading"><h1>${t}</h1><p class="page-description">${descriptions[p || ""] || ""}</p></div>` : `<div class="crumb">${crumb}</div>`}
        ${tbTools()}
      </div>
      <main class="content" id="content" tabindex="-1">${body}</main>
    </div>
  </div>
  <nav class="tabbar" aria-label="เมนูหลัก">${[NAV[0], NAV[1], NAV[2], NAV[5]].map(([href, tt, icn]) => `<a href="${href}" ${isCur(href) ? 'aria-current="page"' : ""}>${ic(icn)}${tt === "สุขภาพระบบ" ? "สุขภาพ" : tt}</a>`).join("")}<details class="mobile-more"><summary aria-label="เมนูเพิ่มเติม">${ic("settings")}เพิ่มเติม</summary><div class="mobile-more-menu">${[NAV[3], NAV[4], NAV[6]].map(([href, tt, icn]) => `<a href="${href}" ${isCur(href) ? 'aria-current="page"' : ""}>${ic(icn)}${tt}</a>`).join("")}${S.demo && SCENES && ME.role !== "viewer" ? `<button type="button" data-show-demo>${ic("flask")}แผงนำเสนอ</button>` : ""}</div></details></nav>
  ${S.siren && ME.role !== "viewer" ? `<button class="siren-fab" type="button" data-silence>${ic("siren", "lg")}ปิดไซเรน <small>ดับเองใน <span class="num" data-siren-left>${mmss(secsLeft(S.siren.ends_at))}</span></small></button>` : ""}
  ${demoPanel()}`;
  bind(root);
  loadPhoto();
}

/* อัปเดตเฉพาะส่วนที่ขึ้นกับสถานะ เพื่อไม่ให้ฟอร์มที่กำลังกรอกหาย */
let LAST_KEY = "";
function onStatus() {
  // รวมสถานะ "ไม่ทราบ" ไว้ใน key: ตอนต่อ WebSocket ช้า (เช่นผ่าน tunnel) ข้อมูลอาจไม่เปลี่ยน แต่หน้าต้องเปลี่ยนจากไม่ทราบสถานะเป็นปกติ
  const key = JSON.stringify({ ...S, server_time: 0, _unknown: isUnknown() });
  if (key === LAST_KEY && document.getElementById("band")) return;
  LAST_KEY = key;
  refreshTopbar();
  const [p] = route();
  if (!p) return render();
  const band = document.getElementById("band");
  if (band) { band.outerHTML = statusBand(); bind(document.getElementById("root")); }
  const fab = document.querySelector(".siren-fab");
  if (!!fab !== !!(S.siren && ME?.role !== "viewer")) render();
}

function bind(root) {
  const skip = root.querySelector("[data-skip]"); if (skip) skip.onclick = (e) => { e.preventDefault(); document.getElementById("content").focus(); };
  const homePlan = root.querySelector("#home-plan"); if (homePlan) homePlan.ontoggle = () => { if (homePlan.isConnected) PLAN_OPEN = homePlan.open; };
  const stats = root.querySelector("#today-stats"); if (stats) stats.ontoggle = () => { if (stats.isConnected) STATS_OPEN = stats.open; };
  root.querySelectorAll("[data-show-demo]").forEach((b) => (b.onclick = () => { document.body.classList.add("demo-shown"); DEMO_OPEN = true; const d = document.querySelector(".demo"); if (d) d.open = true; b.closest("details")?.removeAttribute("open"); }));
  root.querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => changeMode(b.dataset.mode)));
  root.querySelectorAll("[data-silence]").forEach((b) => (b.onclick = () => pinModal("ปิดไซเรน", "ไซเรนจะหยุดทันที ระบบยังเฝ้าต่อในโหมดเดิม", (pin) => api("/alarm/silence", { method: "POST", body: { pin } }).then((r) => { S = r; render(); toast({ app: "sys", title: "ปิดไซเรนแล้ว", body: "ระบบยังเฝ้าต่อ" }); }))));
  document.querySelectorAll("[data-cancel-siren]").forEach((b) => (b.onclick = () => pinModal("ยกเลิกไซเรน", "ไซเรนภายนอกจะไม่ดังสำหรับเหตุนี้ ระบบยังบันทึกและแจ้ง LINE ตามปกติ",
    (pin) => api("/alarm/cancel", { method: "POST", body: { pin } }).then((r) => { S = r; onStatus(); toast({ app: "sys", title: "ยกเลิกไซเรนแล้ว" }); }))));
  root.querySelectorAll("[data-go]").forEach((b) => (b.onclick = () => (location.hash = b.dataset.go)));
  root.querySelectorAll("[data-logout]").forEach((b) => (b.onclick = async () => { await api("/auth/logout", { method: "POST" }).catch(() => {}); ME = null; WS?.close(); location.hash = "#/login"; render(); }));
  root.querySelectorAll("button[data-f][data-v]").forEach((b) => (b.onclick = () => { F[b.dataset.f] = b.dataset.f === "days" ? +b.dataset.v : b.dataset.v; load(); }));
  const ack = root.querySelector("[data-ack]"); if (ack) ack.onclick = () => act(`/incidents/${DETAIL.id}/ack`);
  root.querySelectorAll("[data-preview]").forEach((a) => (a.onclick = (e) => {
    if (innerWidth <= 900) return; // จอเล็กไปหน้ารายละเอียดเลย
    e.preventDefault();
    api(`/incidents/${a.dataset.preview}`).then((d) => { PREVIEW = d; render(); }).catch(showErr);
  }));
  root.querySelectorAll("[data-ack-id]").forEach((b) => (b.onclick = () => api(`/incidents/${b.dataset.ackId}/ack`, { method: "POST", body: {} }).then(load).catch(showErr)));
  const res = root.querySelector("[data-resolve]"); if (res) res.onclick = () => act(`/incidents/${DETAIL.id}/resolve`);
  root.querySelectorAll("[data-verdict]").forEach((b) => (b.onclick = () => act(`/incidents/${DETAIL.id}/feedback`, { verdict: b.dataset.verdict, reason: b.dataset.verdict === "false_positive" ? DETAIL.verdict_reason || null : null })));
  root.querySelectorAll("[data-reason]").forEach((b) => (b.onclick = () => act(`/incidents/${DETAIL.id}/feedback`, { verdict: "false_positive", reason: b.dataset.reason })));
  const sl = root.querySelector("#sw-line"); if (sl) sl.onchange = (e) => {
    const on = e.target.checked; e.target.checked = !on;
    const go = (pin) => api("/settings/notify", { method: "PUT", body: { line_enabled: on, pin } }).then((r) => { NOTIFY = r; render(); toast({ app: "sys", title: on ? "เปิดส่ง LINE แล้ว" : "ปิดส่ง LINE แล้ว", body: on ? "" : "จะไม่มีการแจ้งเตือนเข้ามือถือจนกว่าจะเปิดอีกครั้ง" }); });
    on ? go(null).catch(showErr) : pinModal("ปิดส่ง LINE", "LINE เป็นช่องทางแจ้งเตือนเดียว ปิดแล้วจะไม่มีการแจ้งเตือนเข้ามือถือเลย ต้องใส่ PIN", go);
  };
  const ex = root.querySelector("#export-form"); if (ex) ex.onsubmit = (e) => { e.preventDefault(); location.href = `${API}/reports/export.csv?days=${root.querySelector("#r-days").value}&include_test=${root.querySelector("#r-test").checked}`; };
  bindDemo();
  bindConfig(root);
  bindTopbar(root);
}
async function act(path, body) {
  try { DETAIL = await api(path, { method: "POST", body: body || {} }); DETAIL = await api(`/incidents/${DETAIL.id}`); render(); } catch (e) { showErr(e); }
}
function changeMode(k) {
  if (k === S.mode) return;
  const go = (pin) => api("/mode", { method: "PUT", body: { mode: k, pin } }).then((r) => { S = r; render(); });
  if (k === "home") pinModal("เปลี่ยนเป็นโหมดอยู่บ้าน", "การลดการป้องกันต้องใส่ PIN ทุกครั้ง", go);
  else go(null).catch(showErr);
}
const showErr = (e) => toast({ app: "sys", title: "ทำรายการไม่สำเร็จ", body: e.message });

let DEMO_ACCOUNTS = null;
function bindLogin() {
  const f = document.getElementById("login-form"); if (!f) return;
  if (DEMO_ACCOUNTS === null) { DEMO_ACCOUNTS = []; fetch(`${API}/demo/accounts`).then((r) => (r.ok ? r.json() : { items: [] })).then((d) => { DEMO_ACCOUNTS = d.items || []; if (DEMO_ACCOUNTS.length && document.getElementById("login-form")) { const u = f.querySelector("#u").value, pw = f.querySelector("#pw").value; render(); const nf = document.getElementById("login-form"); nf.querySelector("#u").value = u; nf.querySelector("#pw").value = pw; } }).catch(() => {}); }
  document.querySelectorAll("[data-demo-user]").forEach((b) => (b.onclick = () => { f.querySelector("#u").value = b.dataset.demoUser; f.querySelector("#pw").value = b.dataset.demoPass; f.querySelector('button[type="submit"]').focus(); }));
  document.getElementById("u").focus();
  f.onsubmit = async (e) => {
    e.preventDefault();
    try {
      ME = await api("/auth/login", { method: "POST", body: { username: f.u.value, password: f.pw.value } });
      if (location.hash.startsWith("#/login")) location.hash = "#/";
      await boot();
    } catch (err) { document.getElementById("root").innerHTML = pageLogin(err.message); bindLogin(); }
  };
}

/* ---------- PIN ---------- */
function pinModal(title, desc, submit) {
  let pin = "", busy = false, msg = "";
  const m = document.getElementById("modal");
  const close = () => { m.innerHTML = ""; document.removeEventListener("keydown", kb, true); };
  const kb = (e) => { if (/^\d$/.test(e.key)) { e.stopPropagation(); press(e.key); } else if (e.key === "Backspace") { pin = pin.slice(0, -1); draw(); } else if (e.key === "Escape") close(); };
  const press = async (n) => {
    if (busy) return; pin += n;
    if (pin.length < 6) return draw();
    busy = true; draw();
    try { await submit(pin); close(); } catch (e) { busy = false; pin = ""; msg = e.message; draw(); }
  };
  const draw = () => {
    m.innerHTML = `<div class="modal-bg"><div class="modal" role="dialog" aria-modal="true" aria-labelledby="pin-h">
      <h2 id="pin-h">${title}</h2><p class="small muted">${desc}</p>
      <div class="pin" aria-label="ใส่ PIN แล้ว ${pin.length} จาก 6 หลัก">${Array.from({ length: 6 }, (_, k) => `<span class="${k < pin.length ? "f" : ""}"></span>`).join("")}</div>
      <p class="err-msg" role="alert">${busy ? "กำลังตรวจสอบ…" : esc(msg)}</p>
      <div class="pad">${[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => `<button type="button" data-n="${n}">${n}</button>`).join("")}<button type="button" data-c>ยกเลิก</button><button type="button" data-n="0">0</button><button type="button" data-b aria-label="ลบ">${ic("x")}</button></div>
      <p class="small muted">ผิด 5 ครั้งใน 15 นาที บัญชีนี้จะใส่ PIN ไม่ได้ 15 นาที</p></div></div>`;
    m.querySelectorAll("[data-n]").forEach((b) => (b.onclick = () => press(b.dataset.n)));
    m.querySelector("[data-c]").onclick = close;
    m.querySelector("[data-b]").onclick = () => { pin = pin.slice(0, -1); draw(); };
  };
  document.addEventListener("keydown", kb, true); draw();
}

/* ---------- ข้อความเด้ง ---------- */
function toast({ app = "sys", title, body = "", note = "", buttons = [] }) {
  const wrap = document.getElementById("toasts");
  const head = app === "line" ? `<span class="appi app-line">LINE</span>LINE · ${APP.name}` : `${ic("info", "sm")}ระบบ`;
  const el = document.createElement("div"); el.className = "toast"; el.setAttribute("role", "status");
  el.innerHTML = `<div class="th">${head}<span>· ตอนนี้</span><button type="button" aria-label="ปิดข้อความ">${ic("x", "sm")}</button></div>
    <div><b>${esc(title)}</b>${body ? `<div class="small muted tbody" style="white-space:pre-line">${esc(body)}</div>` : ""}${note ? `<div class="small" style="color:var(--amber);margin-top:4px">${esc(note)}</div>` : ""}</div>
    ${buttons.length ? `<div class="tbtns">${buttons.map((b, k) => `<button class="btn sm ${k === 0 ? "primary" : ""}" type="button" data-k="${k}">${esc(b[0])}</button>`).join("")}</div>` : ""}`;
  el.querySelector(".th button").onclick = () => el.remove();
  el.querySelectorAll("[data-k]").forEach((b) => (b.onclick = () => { el.remove(); buttons[+b.dataset.k][1](); }));
  wrap.prepend(el);
  while (wrap.children.length > 3) wrap.lastElementChild.remove();
  setTimeout(() => el.remove(), 12000);
}

/* ---------- ข้อมูลตามหน้า ---------- */
let loadSeq = 0;
async function load() {
  const [p, arg] = route(), seq = ++loadSeq;
  if (!ME) return render();
  try {
    if (!p) {
      const [o, l, d] = await Promise.all([api("/incidents?days=7&status=open"), api("/incidents?days=30&limit=5"), api("/stats/summary?days=1")]);
      OPEN = o.items; RECENT = l.items; LAST_INC = RECENT[0] || null; TODAY_HEAT = d.heat.reduce((a, row) => a.map((v, h) => v + row[h]), Array(24).fill(0));
      // คำอธิบาย VLM ล่าสุด: ดูจากเหตุล่าสุดไม่เกิน 3 เรื่อง (เฉพาะเรื่องที่มีกล้อง)
      const withCam = RECENT.filter((i) => i.camera_id && i.level !== "FAIL_SAFE").slice(0, 3);
      const det = await Promise.all(withCam.map((i) => api(`/incidents/${i.id}`).catch(() => null)));
      LAST_VLM = null;
      for (const x of det) { const e = x && [...(x.events || [])].reverse().find((ev) => ev.vlm_text); if (e) { LAST_VLM = { inc: x, ev: e }; break; } }
    }
    else if (p === "incidents" && arg) DETAIL = await api(`/incidents/${arg}`);
    else if (p === "incidents") {
      LIST = (await api(`/incidents?days=${F.days}${F.level ? `&level=${F.level}` : ""}${F.status ? `&status=${F.status}` : ""}`)).items;
      const want = LIST.find((i) => i.id === PREVIEW?.id) || LIST.find((i) => i.status === "open") || LIST[0];
      PREVIEW = want ? await api(`/incidents/${want.id}`).catch(() => null) : null;
    }
    else if (p === "summary") SUMMARY = await api("/stats/summary?days=7");
    else if (p === "reports") { [QUALITY, HEALTH] = await Promise.all([api("/stats/quality?days=7"), api("/health")]); }
    else if (p === "health") HEALTH = await api("/health");
    else if (p === "settings" && arg === "notify") { [NOTIFY] = await Promise.all([api("/settings/notify"), loadNotifyPrefs()]); }
    else if (p === "settings" && arg === "esp32") await Promise.all([loadEsp(), loadConfig()]);
    else if (p === "settings" && arg === "data" && ME.role === "owner") await loadData();
    else if (p === "settings" && arg === "schedule") { SCHED = await api("/schedules"); }
    else if (p === "settings" && arg === "users" && ME.role === "owner") USERS = (await api("/users")).items;
    else if (p === "settings" && arg === "system" && ME.role === "owner") await Promise.all([loadWatchdog(), loadAudit(), loadConfig(), loadSysCfg()]);
    else if (p === "cameras" || p === "settings") await loadConfig();
  } catch (e) { if (e.status === 404) DETAIL = null; else if (e.status !== 401) showErr(e); }
  // หน้าตั้งค่าที่ยังแก้ค้างอยู่: อัปเดตข้อมูลเงียบ ๆ ไม่วาดหน้าใหม่ทับช่องที่กำลังพิมพ์
  if (seq === loadSeq && !(p === "settings" && DIRTY)) render();
}
let reloadTimer = null;
const reloadSoon = () => { clearTimeout(reloadTimer); reloadTimer = setTimeout(load, 250); };

/* ---------- WebSocket ---------- */
function connect() {
  if (!ME) return;
  WS = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  WS.onopen = () => { WS_OK = true; BACKOFF = 1000; refreshTopbar(); };
  WS.onmessage = (m) => {
    LAST_MSG = Date.now();
    const { type, data } = JSON.parse(m.data);
    if (type === "status") { S = data; SKEW = Date.parse(data.server_time) - Date.now(); LAST_STATUS_AT = Date.parse(data.server_time); onStatus(); }
    else if (type === "incident") {
      reloadSoon(); // ข้อความเด้งมาจาก "notify" เท่านั้น ไม่ซ้ำกับแถบสถานะ
    } else if (type === "notify") {
      playAlertSound(data.level);
      toast({ app: "line", title: `${LV[data.level].th}: ${BEH[data.behavior] || data.behavior}`, body: data.text.split("\n").slice(1).join("\n"),
        note: [data.status === "dry_run" ? "จำลองการส่ง: ยังไม่ได้ใส่ token ของบัญชีจริง" : "", data.status === "failed" ? `ส่งไม่สำเร็จ: ${data.error}` : "", data.status === "skipped" ? `ไม่ได้ส่ง: ${data.error}` : ""].filter(Boolean).join(" · "),
        buttons: data.incident_id ? [["เปิดแดชบอร์ด", () => (location.hash = `#/incidents/${data.incident_id}`)]] : [] });
      reloadSoon();
    } else if (type === "config") { loadConfig().then(() => { if (!document.getElementById("modal").innerHTML && !(route()[0] === "settings" && DIRTY)) render(); }); }
    else if (type === "watchdog") { const [p, a] = route(); if (p === "settings" && a === "system") loadWatchdog().then(() => { if (!DIRTY && !document.getElementById("modal").innerHTML) render(); }); }
    else if (type === "demo") { RUNNING = data.running; const d = document.querySelector(".demo"); if (d) d.outerHTML = demoPanel(); bindDemo(); }
  };
  WS.onclose = (e) => {
    WS_OK = false;
    if (e.code === 4401) { ME = null; location.hash = "#/login"; return render(); }
    refreshTopbar();
    onStatus();
    setTimeout(connect, BACKOFF); BACKOFF = Math.min(BACKOFF * 2, 15000);
  };
}
setInterval(() => { if (WS && WS.readyState === 1) WS.send("ping"); }, 20000);

/* ---------- นาฬิกาและนับถอยหลัง ---------- */
setInterval(() => {
  const iso = new Date(nowMs()).toISOString();
  document.querySelectorAll("[data-clock-full]").forEach((e) => (e.textContent = `${fD(nowMs())} ${fT(iso)}`));
  if (S?.siren) document.querySelectorAll("[data-siren-left]").forEach((e) => (e.textContent = mmss(secsLeft(S.siren.ends_at))));
  if (S?.pending?.siren_deadline) document.querySelectorAll("[data-pending-left]").forEach((e) => (e.textContent = mmss(secsLeft(S.pending.siren_deadline))));
  if (ME && S && isUnknown() !== document.querySelector("#band")?.classList.contains("s-unknown")) onStatus();
}, 1000);

/* ---------- แผงนำเสนอ (โหมดสาธิตเท่านั้น) ---------- */
function demoPanel() {
  if (!S?.demo || !SCENES || ME?.role === "viewer") return "";
  return `<details class="demo" ${DEMO_OPEN ? "open" : ""}>
    <summary>แผงนำเสนอ</summary>
    <div class="scn">${SCENES.map((s) => `<button type="button" data-play="${s.id}" data-running="${RUNNING == s.id}"><kbd>${s.id}</kbd>${s.name}</button>`).join("")}
      ${ME.role === "owner" ? `<button type="button" data-reset><kbd>0</kbd>ล้างข้อมูลและเริ่มใหม่</button>
        <label class="seed-opt"><input type="checkbox" data-seed ${DEMO_SEED ? "checked" : ""}>ใส่ข้อมูลตัวอย่างย้อนหลัง 7 วัน</label>` : ""}</div>
    <span class="muted">ฉากส่งข้อมูลเข้า backend ผ่านเส้นทางเดียวกับ pipeline จริง · ปุ่มลัด 1–5, 0 · P ซ่อนแผง</span>
  </details>`;
}
function bindDemo() {
  const d = document.querySelector(".demo"); if (!d) return;
  d.ontoggle = () => { DEMO_OPEN = d.open; };
  d.querySelectorAll("[data-play]").forEach((b) => (b.onclick = () => play(+b.dataset.play)));
  const r = d.querySelector("[data-reset]"); if (r) r.onclick = () => resetDemo();
  const sd = d.querySelector("[data-seed]"); if (sd) sd.onchange = () => resetDemo(sd.checked);
}
const play = (n) => api(`/demo/play/${n}`, { method: "POST" }).then(() => { if (route()[0]) location.hash = "#/"; }).catch(showErr);
/* seed: true = ใส่ข้อมูลตัวอย่าง 7 วัน · false = เริ่มจาก 0 · ไม่ระบุ = ตามที่เลือกไว้ (ค่านี้อยู่ใน backend จึงคงไว้หลังรีสตาร์ท) */
const resetDemo = (seed) => api(`/demo/reset${seed == null ? "" : `?seed=${seed}`}`, { method: "POST" })
  .then((r) => { DEMO_SEED = r.seed; document.getElementById("toasts").innerHTML = ""; load(); toast({ app: "sys", title: r.seed ? "ล้างแล้ว ใส่ข้อมูลตัวอย่าง 7 วัน" : "ล้างแล้ว เริ่มจาก 0", body: "" }); }).catch(showErr);
addEventListener("keydown", (e) => {
  if (!ME || !S?.demo || e.target.closest?.("input,select,textarea") || document.getElementById("modal").innerHTML) return;
  if (location.hash.startsWith("#/settings")) return; // ตัวแก้พื้นที่ใช้คีย์บอร์ด
  if (/^[1-5]$/.test(e.key)) play(+e.key);
  else if (e.key === "0" && ME.role === "owner") resetDemo();
  else if ("pPป".includes(e.key)) document.body.classList.toggle("shot");
});

/* ---------- ภาพกล้องจริง: วางไฟล์ web/assets/cam-front.jpg ---------- */
let PHOTO = null, PHOTO_TRIED = false;
function loadPhoto() {
  const apply = () => document.querySelectorAll("[data-photo]").forEach((el) => { el.style.backgroundImage = `url(${PHOTO})`; el.closest(".cam")?.classList.add("has-photo"); });
  if (PHOTO) return apply();
  if (PHOTO_TRIED) return; PHOTO_TRIED = true;
  const img = new Image(); img.onload = () => { PHOTO = "assets/cam-front.jpg"; apply(); }; img.src = "assets/cam-front.jpg";
}

/* ---------- เริ่มต้น ---------- */
async function boot() {
  try { ME = await api("/me"); } catch { ME = null; }
  if (!ME) { if (!location.hash.startsWith("#/login")) location.hash = "#/login"; return render(); }
  S = await api("/status"); SKEW = Date.parse(S.server_time) - Date.now(); LAST_STATUS_AT = Date.parse(S.server_time); LAST_MSG = Date.now();
  await Promise.all([loadConfig(), loadSysCfg().catch(() => {})]);
  if (S.demo && ME.role !== "viewer") { const d = await api("/demo/scenes"); SCENES = d.scenes; DEMO_SEED = d.seed !== false; }
  if (!WS || WS.readyState > 1) connect();
  await load();
}
const q = new URLSearchParams(location.search);
const SYS_DARK = matchMedia("(prefers-color-scheme: dark)");
THEME = q.get("theme") === "dark" ? "dark" : q.get("theme") === "light" ? "light" : store.get("theme", null) || (SYS_DARK.matches ? "dark" : "light");
SYS_DARK.addEventListener?.("change", (e) => { if (!store.get("theme", null) && !q.get("theme")) { THEME = e.matches ? "dark" : "light"; render(); } });
if (q.get("shot") === "1") document.body.classList.add("shot");
addEventListener("hashchange", () => { scrollTo(0, 0); load(); });
boot();
