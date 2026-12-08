/* ภาพกล้อง, หน้ากล้อง (เลือกจำนวนช่อง/เลือกกล้อง), ตัวแก้พื้นที่บนภาพกล้อง และหน้าตั้งค่าที่บันทึกลง backend จริง
   โหลดก่อน app.js · ใช้ฟังก์ชันกลางจาก app.js (api, ic, esc, toast, pinModal, render, S, ME) ตอนถูกเรียกเท่านั้น */
"use strict";

let CONFIG = null;              // {version, detection, cameras:[{..., zones:[]}]}
let SCHED = null, USERS = null;
let DIRTY = null;               // ข้อความเตือนเมื่อมีการแก้ที่ยังไม่บันทึก
let ZED = null;                 // สถานะตัวแก้พื้นที่
const ZK = {
  fence_line: { th: "เส้นรั้ว", icon: "spline", min: 2 },
  watch: { th: "พื้นที่เฝ้าระวัง", icon: "square-dashed", min: 3 },
  ignore: { th: "พื้นที่ยกเว้น", icon: "x", min: 3 },
  privacy_mask: { th: "บังความเป็นส่วนตัว", icon: "eye", min: 3 },
};
const DAYS = ["จ.", "อ.", "พ.", "พฤ.", "ศ.", "ส.", "อา."];
const SRC_TYPE = { url: "URL (ภาพหรือวิดีโอ)", sample: "ไฟล์ในเครื่อง (web/samples)", go2rtc: "สตรีมจาก go2rtc", demo: "ภาพจำลอง (ไม่มีกล้องจริง)" };
const IMG_RE = /\.(jpe?g|png|webp|gif)(\?|#|$)/i, VID_RE = /\.(mp4|webm|mov|m4v|ogv|ogg)(\?|#|$)/i, HLS_RE = /\.m3u8(\?|#|$)/i;
/* ชนิดของ URL ดูจากนามสกุล (เบราว์เซอร์อ่าน Content-Type ข้ามเว็บไม่ได้) · ไม่รู้ชนิด = ลองเป็นภาพก่อน ไม่ขึ้นค่อยลองเป็นวิดีโอ */
const urlKind = (u) => (HLS_RE.test(u) ? "hls" : VID_RE.test(u) ? "video" : IMG_RE.test(u) ? "image" : "unknown");
const camByKey = (k) => CONFIG?.cameras.find((c) => c.key === k);
const camById = (id) => CONFIG?.cameras.find((c) => c.id === +id);
const loadConfig = async () => { CONFIG = await api("/config"); };
const store = {
  get(k, d) { try { const v = localStorage.getItem("aiids." + k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem("aiids." + k, JSON.stringify(v)); } catch { /* ใช้ค่าเริ่มต้น */ } },
};
const clone = (o) => JSON.parse(JSON.stringify(o));

/* ---------- วาดพื้นที่ทับภาพกล้อง (viewBox 1600×900, พิกัดเก็บเป็น 0..1) ---------- */
const P2 = ([x, y]) => `${(x * 1600).toFixed(1)},${(y * 900).toFixed(1)}`;
function fenceArrows(z) {
  const p = z.points, k = Math.max(0, Math.floor((p.length - 1) / 2)), a = p[k], b = p[k + 1] || p[k];
  const mx = ((a[0] + b[0]) / 2) * 1600, my = ((a[1] + b[1]) / 2) * 900;
  let dx = (b[0] - a[0]) * 1600, dy = (b[1] - a[1]) * 900; const len = Math.hypot(dx, dy) || 1; dx /= len; dy /= len;
  const nx = -dy, ny = dx; // ด้าน "ในบ้าน" = ด้านขวาของทิศที่วาดเส้น
  const arrow = (s) => { const ex = mx + nx * 70 * s, ey = my + ny * 70 * s, hx = nx * 22 * s, hy = ny * 22 * s;
    return `<line x1="${mx}" y1="${my}" x2="${ex}" y2="${ey}" stroke="#3DBE83" stroke-width="5"/><polygon points="${ex + hx},${ey + hy} ${ex - hy * 0.8},${ey + hx * 0.8} ${ex + hy * 0.8},${ey - hx * 0.8}" fill="#3DBE83"/>`; };
  return z.direction === "both" ? arrow(1) + arrow(-1) : arrow(z.direction === "out" ? -1 : 1);
}
function zoneShape(z, i, selected) {
  if (z.enabled === false && !selected) return "";
  const op = z.enabled === false ? ' opacity=".35"' : "", sel = selected ? ' class="z-sel"' : "";
  const pts = z.points.map(P2).join(" "), lx = z.points[0][0] * 1600 + 8, ly = z.points[0][1] * 900 - 14;
  const label = `<text x="${lx}" y="${ly}" fill="#fff" font-size="30" font-family="IBM Plex Sans Thai" paint-order="stroke" stroke="rgba(0,0,0,.55)" stroke-width="6">${esc(z.name)}</text>`;
  if (z.kind === "fence_line") return `<g data-zi="${i}"${op}${sel}><polyline points="${pts}" fill="none" stroke="transparent" stroke-width="40"/><polyline points="${pts}" fill="none" stroke="#3DBE83" stroke-width="6" stroke-dasharray="20 12"/>${fenceArrows(z)}${label}</g>`;
  const style = { watch: 'fill="rgba(244,183,64,.18)" stroke="#F4B740" stroke-width="4"', ignore: 'fill="rgba(200,210,205,.18)" stroke="#C9D3CE" stroke-width="4" stroke-dasharray="10 10"', privacy_mask: 'fill="rgba(10,14,12,.88)" stroke="#fff" stroke-width="2" stroke-dasharray="8 8"' }[z.kind];
  return `<g data-zi="${i}"${op}${sel}><polygon points="${pts}" ${style}/>${label}</g>`;
}
const zoneShapes = (zones, sel = -1) => (zones || []).map((z, i) => zoneShape(z, i, i === sel)).join("");
/* หน้าดูกล้องไม่วาดเส้น/เขต (แสดงเฉพาะในตัวแก้พื้นที่) แต่ยังบังความเป็นส่วนตัวไว้ เพราะเป็นการบังภาพจริง ไม่ใช่เครื่องหมาย */
const privacyShapes = (zones) => (zones || []).filter((z) => z.kind === "privacy_mask" && z.enabled !== false)
  .map((z) => `<polygon points="${z.points.map(P2).join(" ")}" fill="#0B100E"/>`).join("");

/* ---------- ภาพกล้อง ---------- */
function detBox(det) {
  const [x1, y1, x2, y2] = det.bbox, col = BOXC[det.level] || "#FF5A5A";
  const label = `บุคคล ${det.confidence != null ? det.confidence.toFixed(2) : ""}`.trim();
  return `<rect x="${x1 * 1600}" y="${y1 * 900}" width="${(x2 - x1) * 1600}" height="${(y2 - y1) * 900}" fill="none" stroke="${col}" stroke-width="5" rx="4"/>
    <rect x="${x1 * 1600}" y="${y1 * 900 - 56}" width="${label.length * 24 + 28}" height="50" rx="8" fill="${col}"/>
    <text x="${x1 * 1600 + 14}" y="${y1 * 900 - 20}" fill="#120C0C" font-size="34" font-weight="600" font-family="IBM Plex Sans Thai">${label}</text>`;
}
function feed(c, o = {}) {
  if (!c) return `<div class="cam"><div class="offline">${ic("video", "lg")}<div><b>ยังไม่ได้เลือกกล้อง</b></div></div></div>`;
  const online = S?.cameras_online?.[c.key] ?? true;
  const det = o.det !== false && S?.last_detection?.source === `cam:${c.key}` ? S.last_detection : null;
  let media = "", srcBadge = "";
  const ref = (c.source_ref || "").trim();
  if (c.source_type === "sample" && ref) { const u = `samples/${encodeURIComponent(ref)}`; media = IMG_RE.test(ref) ? mediaImg(u) : mediaVid(u); srcBadge = "ไฟล์ในเครื่อง"; }
  else if (c.source_type === "url" && ref) {
    const k = urlKind(ref);
    media = k === "hls" ? mediaVid(ref, true) : k === "video" ? mediaVid(ref) : mediaImg(ref, c.opts?.refresh_sec || 2, k === "unknown");
    srcBadge = k === "hls" ? "สตรีม HLS" : k === "video" ? "วิดีโอจาก URL" : "ภาพจาก URL";
  }
  else if (c.source_type === "url" || c.source_type === "sample") { media = `<div class="offline"><img class="feed-empty-art" src="assets/empty-camera-offline.webp" alt=""><div><b>ยังไม่ได้ใส่แหล่งภาพ</b><br><span class="small" style="opacity:.85">ตั้งค่าที่ ตั้งค่า → กล้อง</span></div></div>`; srcBadge = "ยังไม่ตั้งค่า"; }
  else if (c.source_type === "go2rtc") { media = `<div class="offline"><img class="feed-empty-art" src="assets/empty-camera-offline.webp" alt=""><div><b>ยังไม่ได้ต่อ go2rtc</b><br><span class="small" style="opacity:.85">สตรีม "${esc(c.source_ref || c.key)}" จะแสดงเมื่อติดตั้งกล้องจริง</span></div></div>`; srcBadge = "go2rtc"; }
  else { media = `<canvas class="feed-media" data-sim="${c.key}"></canvas>`; srcBadge = "ภาพจำลอง"; }
  return `<div class="cam" data-feed="${c.key}">
    ${c.key === "front" ? '<div class="photo" data-photo></div>' : ""}${scene(c.key)}${media}
    <svg class="ov" viewBox="0 0 1600 900" preserveAspectRatio="none" aria-hidden="true">${o.zones === true ? zoneShapes(c.zones) : o.zones === false ? "" : privacyShapes(c.zones)}${det ? detBox(det) : ""}</svg>
    <div class="offline media-err"><img class="feed-empty-art" src="assets/empty-camera-offline.webp" alt=""><div><b>เปิดแหล่งภาพไม่ได้</b><br><span class="small" style="opacity:.85">ตรวจ URL หรือเครือข่าย แล้วกดทดสอบภาพ</span></div></div>
    ${!online && c.enabled && c.id != null ? `<div class="offline"><img class="feed-empty-art" src="assets/empty-camera-offline.webp" alt=""><div><b>${esc(c.name)} ขาดการเชื่อมต่อ</b><br><span style="opacity:.85">กำลังลองเชื่อมต่อใหม่</span></div></div>` : ""}
    <span class="badge tl">${o.still ? ic("clock", "sm") + "ภาพนิ่ง" : { sample: "ไฟล์ในเครื่อง", url: "จาก URL", go2rtc: "รอเชื่อมต่อ" }[c.source_type] || "สาธิต"} · ${esc(c.name || "กล้องใหม่")}</span>
    ${o.badge !== false ? `<span class="badge tr">${ic("video", "sm")}${srcBadge}</span>` : ""}
    ${o.still ? "" : `<span class="badge bl"><time data-clock-full>${fD(nowMs())} ${fT(new Date(nowMs()).toISOString())}</time></span>`}
  </div>`;
}

const mediaVid = (src, hls) => `<video class="feed-media" ${hls ? `data-hls="${esc(src)}"` : `src="${esc(src)}"`} autoplay muted loop playsinline data-media></video>`;
const mediaImg = (src, every, tryVideo) => `<img class="feed-media" src="${esc(src)}" alt="" data-media ${every ? `data-refresh="${every}"` : ""} ${tryVideo ? "data-try-video" : ""}>`;

/* HLS (.m3u8): Safari เล่นเอง · Chrome/Edge ใช้ hls.js (เก็บในเว็บ โหลดเมื่อมีสตรีม HLS เท่านั้น) */
let hlsLib = null;
const HLS_ON = new Map(); // video -> hls instance
const loadHlsLib = () => hlsLib || (hlsLib = new Promise((res, rej) => {
  const sc = document.createElement("script"); sc.src = "vendor/hls.light.min.js?v=1.7.3";
  sc.onload = () => res(window.Hls); sc.onerror = () => { hlsLib = null; rej(new Error("โหลด hls.js ไม่ได้")); }; document.head.append(sc);
}));
async function attachHls(v, src = v.dataset.hls) {
  v.dataset.hlsOn = "1";
  if (v.canPlayType("application/vnd.apple.mpegurl")) { v.src = src; return; }
  const Hls = await loadHlsLib().catch(() => null);
  if (!Hls?.isSupported()) { v.closest(".cam")?.setAttribute("data-err", ""); return; }
  // ปิด worker: CSP ไม่อนุญาต worker จาก blob และสตรีมกล้องบ้านเดียวไม่หนักพอให้ต้องใช้
  const h = new Hls({ enableWorker: false, lowLatencyMode: true, backBufferLength: 10, manifestLoadingMaxRetry: 2 });
  h.on(Hls.Events.ERROR, (_, d) => { if (d.fatal) v.closest(".cam")?.setAttribute("data-err", ""); });
  h.loadSource(src); h.attachMedia(v); HLS_ON.set(v, h);
}

/* แหล่งภาพโหลดไม่ได้ → ถ้าไม่รู้ชนิด ลองเปิดเป็นวิดีโอก่อน · ยังไม่ได้ค่อยแสดงข้อความในกรอบภาพแทนภาพแตก */
addEventListener("error", (e) => {
  const m = e.target; if (!m?.matches?.("[data-media]")) return;
  if (m.matches("img[data-try-video]")) { const src = m.dataset.base || m.getAttribute("src"); m.outerHTML = mediaVid(src); return; }
  m.closest(".cam")?.setAttribute("data-err", "");
}, true);
addEventListener("load", (e) => { const m = e.target; if (m?.matches?.("img[data-media]")) m.closest(".cam")?.removeAttribute("data-err"); }, true);
addEventListener("loadeddata", (e) => { const m = e.target; if (m?.matches?.("video[data-media]")) m.closest(".cam")?.removeAttribute("data-err"); }, true);
setInterval(() => {
  const t = Date.now();
  document.querySelectorAll("video[data-hls]:not([data-hls-on])").forEach((v) => attachHls(v));
  HLS_ON.forEach((h, v) => { if (!v.isConnected) { h.destroy(); HLS_ON.delete(v); } }); // หน้าวาดใหม่ → ปิดสตรีมเก่า ไม่ให้โหลดค้าง
  document.querySelectorAll("img[data-refresh]").forEach((m) => {
    const failing = m.closest(".cam")?.hasAttribute("data-err"); // โหลดไม่ได้ → ลองใหม่ห่างขึ้น ไม่ยิงถี่
    const every = Math.max(+m.dataset.refresh * 1000, failing ? 15000 : 0), last = +(m.dataset.at || 0);
    if (t - last < every || !m.complete) return;
    const base = m.dataset.base || (m.dataset.base = m.getAttribute("src"));
    m.dataset.at = t; m.src = `${base}${base.includes("?") ? "&" : "?"}_t=${t}`;
  });
}, 1000);

/* ภาพจำลอง: กรอบตรวจจับเคลื่อนที่เอง (คนเดินผ่านนอกรั้ว = ปกติ) ให้เห็นว่าภาพยังสดอยู่ */
const SIM_PATH = {
  front: (t) => { const u = (t / 14000) % 1; return { x: -0.08 + u * 1.16, y: 0.36, w: 0.045, h: 0.22, label: "บุคคล 0.82" }; },
  side: (t) => { const u = (t / 11000) % 1; return { x: 0.46, y: 0.05 + u * 0.75, w: 0.06, h: 0.24, label: "บุคคล 0.79" }; },
  garage: (t) => { const u = (t / 9000) % 1; return { x: 1.05 - u * 1.3, y: 0.55, w: 0.22, h: 0.2, label: "รถยนต์ 0.91" }; },
};
/* เป็นภาพกล้อง ไม่ใช่ลูกเล่นตกแต่ง จึงแสดงเสมอ · ถ้าผู้ใช้ตั้งให้ลดภาพเคลื่อนไหว ขยับเป็นจังหวะทุก 1 วินาทีแทนการเลื่อนลื่น */
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
let lastSim = -1e9;
function simTick(t) {
  if (REDUCED && t - lastSim < 1000) return requestAnimationFrame(simTick);
  lastSim = t;
  document.querySelectorAll("canvas[data-sim]").forEach((cv) => {
    const r = cv.getBoundingClientRect(); if (!r.width) return;
    const dpr = Math.min(2, devicePixelRatio || 1), W = Math.round(r.width * dpr), H = Math.round(r.height * dpr);
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    const g = cv.getContext("2d"); g.clearRect(0, 0, W, H);
    const key = cv.dataset.sim;
    if (S?.last_detection?.source === `cam:${key}`) return; // มีกรอบจริงจาก backend อยู่แล้ว
    const f = (SIM_PATH[key] || SIM_PATH.side)(t + key.length * 3000), x = f.x * W, y = f.y * H, w = f.w * W, h = f.h * H;
    g.strokeStyle = "rgba(201,211,206,.9)"; g.lineWidth = 2 * dpr; g.strokeRect(x, y, w, h);
    g.font = `600 ${12 * dpr}px "IBM Plex Sans Thai", sans-serif`; const tw = g.measureText(f.label).width + 10 * dpr;
    g.fillStyle = "rgba(201,211,206,.9)"; g.fillRect(x, y - 18 * dpr, tw, 16 * dpr);
    g.fillStyle = "#121916"; g.fillText(f.label, x + 5 * dpr, y - 6 * dpr);
  });
  requestAnimationFrame(simTick);
}
requestAnimationFrame(simTick);

/* ---------- หน้ากล้อง ---------- */
const LAYOUTS = [1, 2, 4, 9];
function pageCameras() {
  if (!CONFIG) return `<div class="loading">กำลังโหลด…</div>`;
  const cams = CONFIG.cameras.filter((c) => c.enabled);
  const n = LAYOUTS.includes(store.get("layout", 4)) ? store.get("layout", 4) : 4;
  const saved = store.get("slots", []);
  const slots = Array.from({ length: n }, (_, i) => (saved[i] && camByKey(saved[i])?.enabled ? saved[i] : cams[i]?.key || ""));
  const online = cams.filter((c) => S?.cameras_online?.[c.key]).length;
  const grid = (k) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${k === 1 ? '<rect x="3" y="3" width="18" height="18" rx="2"/>' : k === 2 ? '<rect x="3" y="5" width="8" height="14" rx="1.5"/><rect x="13" y="5" width="8" height="14" rx="1.5"/>' : k === 4 ? '<rect x="3" y="3" width="8" height="8" rx="1.5"/><rect x="13" y="3" width="8" height="8" rx="1.5"/><rect x="3" y="13" width="8" height="8" rx="1.5"/><rect x="13" y="13" width="8" height="8" rx="1.5"/>' : [0, 1, 2].flatMap((r) => [0, 1, 2].map((c) => `<rect x="${3 + c * 6.3}" y="${3 + r * 6.3}" width="5" height="5" rx="1"/>`)).join("")}</svg>`;
  return `
  <div class="filters" role="toolbar" aria-label="รูปแบบการแสดงกล้อง">
    <div class="seg seg-inline" role="group" aria-label="จำนวนช่อง">${LAYOUTS.map((k) => `<button type="button" data-layout="${k}" aria-pressed="${n === k}" aria-label="${k} ช่อง">${grid(k)}<span>${k} ช่อง</span></button>`).join("")}</div>
    <span class="small muted" style="margin-left:auto">ออนไลน์ ${online} จาก ${cams.length} กล้อง${ME.role === "owner" ? ` · <a href="#/settings/cameras">จัดการกล้อง</a>` : ""}</span>
  </div>
  <div class="cam-grid" style="--cols:${n === 1 ? 1 : n === 9 ? 3 : 2}">
    ${slots.map((key, i) => { const c = camByKey(key); return `<section class="card cam-tile" aria-label="ช่องที่ ${i + 1}">
      <div class="tile-h">
        <select class="input sm-input" data-slot="${i}" aria-label="เลือกกล้องช่องที่ ${i + 1}">
          <option value="">— เลือกกล้อง —</option>${cams.map((x) => `<option value="${x.key}" ${x.key === key ? "selected" : ""}>${esc(x.name)}</option>`).join("")}
        </select>
        ${c ? `<span class="chip ${S?.cameras_online?.[c.key] ? "lv-OK" : "lv-INTRUDER"}">${S?.cameras_online?.[c.key] ? "ออนไลน์" : "ขาดการติดต่อ"}</span>` : ""}
        ${c && n > 1 ? `<button class="iconbtn" type="button" data-solo="${c.key}" aria-label="ดู ${esc(c.name)} เต็มจอ">${ic("chevron-right")}</button>` : ""}
      </div>
      ${feed(c, { badge: n <= 4 })}
    </section>`; }).join("")}
  </div>
  ${camZonesCard()}
  ${cams.length < n ? `<p class="note">${ic("info", "sm")}มีกล้องที่เปิดใช้ ${cams.length} ตัว ช่องที่เหลือว่างไว้ · เพิ่มกล้องได้ที่ ตั้งค่า → กล้อง</p>` : ""}`;
}
/* การ์ด "โซนตรวจจับ" ตามแบบร่าง Cameras · แสดงอย่างเดียว แก้ได้ที่ ตั้งค่า → รั้วเสมือนและพื้นที่ (ต้องใส่ PIN) */
function camZonesCard() {
  const KIND = { fence_line: "แนวรั้ว", watch: "พื้นที่เฝ้าระวัง", ignore: "พื้นที่ยกเว้น", privacy_mask: "บังความเป็นส่วนตัว" };
  const zones = (CONFIG.cameras || []).flatMap((c) => (c.zones || []).map((z) => ({ ...z, cam: c.name })));
  if (!zones.length) return "";
  return `<section class="card g-zones" aria-labelledby="h-zones"><div class="card-h"><h2 id="h-zones">โซนตรวจจับ</h2>${ME.role === "owner" ? `<a class="act" href="#/settings/zones">แก้โซน ${ic("chevron-right", "sm")}</a>` : ""}</div>
    <div class="card-b"><ul class="g-rows">${zones.map((z) => `<li><span><b>${esc(z.name)}</b><span class="small muted"> · ${KIND[z.kind] || z.kind} · ${esc(z.cam)}${z.kind === "privacy_mask" ? " · บังตลอดเวลา" : ` · ใช้ในโหมด ${(z.active_modes || []).map((m) => MODES[m]?.th || m).join(", ")}`}</span></span><span class="chip ${z.enabled ? "lv-OK" : "lv-NORMAL"}">${z.enabled ? "เปิด" : "ปิด"}</span></li>`).join("")}</ul></div></section>`;
}
function bindCameras(root) {
  root.querySelectorAll("[data-layout]").forEach((b) => (b.onclick = () => { store.set("layout", +b.dataset.layout); render(); }));
  root.querySelectorAll("[data-slot]").forEach((s) => (s.onchange = () => {
    const n = store.get("layout", 4), cur = Array.from({ length: n }, (_, i) => root.querySelector(`[data-slot="${i}"]`)?.value || "");
    store.set("slots", cur); render();
  }));
  root.querySelectorAll("[data-solo]").forEach((b) => (b.onclick = () => { store.set("layout", 1); store.set("slots", [b.dataset.solo]); render(); }));
}

/* ---------- ตั้งค่า ---------- */
function pageSettingsV2(t) {
  t = SETTING_KEYS.includes(t) ? t : "zones";
  const ro = ME.role !== "owner" && t !== "notify" ? `<div class="proto-note">${ic("lock", "sm")}ดูได้อย่างเดียว · แก้ไขได้เฉพาะเจ้าของบ้าน</div>` : "";
  const body = !CONFIG ? `<div class="loading">กำลังโหลด…</div>`
    : { zones: tabZones, cameras: tabCameras, detection: tabDetection, schedule: tabSchedule, esp32: tabEsp32, notify: tabNotify, data: tabData, users: tabUsers, system: tabSystem }[t]();
  return `<div class="set-wrap ${t === "zones" ? "wide" : ""}">${settingsNav(t)}<div class="set-body stack">${ro}${body}</div></div>`;
}
const owner = () => ME.role === "owner";

/* --- รั้วเสมือนและพื้นที่ --- */
function zedInit(camId) {
  const c = camById(camId) || CONFIG.cameras[0];
  ZED = { camId: c.id, zones: clone(c.zones || []), sel: (c.zones || []).length ? 0 : null, vsel: null, dirty: false, drag: null, move: null };
}
function zedDirty() { ZED.dirty = true; DIRTY = "พื้นที่ที่แก้ยังไม่ได้บันทึก"; const s = document.getElementById("ze-state"); if (s) s.innerHTML = zedStateText(); }
const zedStateText = () => ZED.dirty ? `<span style="color:var(--amber);font-weight:600">${ic("info", "sm")} ยังไม่ได้บันทึก</span>` : `<span class="muted">ตัวตรวจจับใช้พื้นที่ฉบับที่ ${CONFIG.version}</span>`;
function tabZones() {
  if (!ZED || !camById(ZED.camId)) zedInit(store.get("zedCam", CONFIG.cameras[0]?.id));
  const c = camById(ZED.camId), z = ZED.sel != null ? ZED.zones[ZED.sel] : null, ed = owner();
  const kindBtns = Object.entries(ZK).map(([k, v]) => `<button class="btn sm" type="button" data-add="${k}" ${ed ? "" : "disabled"}>${ic("plus", "sm")}${v.th}</button>`).join("");
  return `
  <div class="zone-ed">
    <section class="card" style="overflow:hidden">
      <div class="card-h" style="flex-wrap:wrap">
        ${CONFIG.cameras.length > 1 ? `<select class="input sm-input" id="ze-cam" aria-label="เลือกกล้อง">${CONFIG.cameras.map((x) => `<option value="${x.id}" ${x.id === c.id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select>` : `<h2>${esc(c.name)}</h2>`}
        <div class="act tool">${kindBtns}</div>
      </div>
      <div class="ze-stage">${feed(c, { zones: false, det: false, still: true, badge: false })}
        <svg id="ze-svg" class="ze-svg" viewBox="0 0 1600 900" preserveAspectRatio="none" role="application" aria-label="พื้นที่บนภาพกล้อง ลากเพื่อย้ายหรือปรับรูปร่าง">${zedSvg()}</svg>
        <div id="ze-tools" class="ze-tools-wrap">${zedTools()}</div>
      </div>
      <div class="card-b small muted" style="border-top:1px solid var(--line)">กดปุ่มด้านบนเพื่อเพิ่ม แล้ว<b>ลากในพื้นที่</b>เพื่อย้าย · ลากจุดสีขาวเพื่อปรับรูปร่าง · คลิกจุดเล็กกลางเส้นเพื่อเพิ่มจุด · คลิกพื้นที่แล้วกดลบได้ที่ปุ่มบนภาพ หรือกด Delete · ปุ่มลูกศรเลื่อนทีละนิด (Shift เลื่อนไกลขึ้น)</div>
    </section>
    <div class="stack">
      <section class="card"><div class="card-h"><h2>พื้นที่ของกล้องนี้</h2><span class="act small muted">${ZED.zones.length} พื้นที่</span></div>
        ${ZED.zones.length ? `<ul class="zl" style="padding:4px 18px">${ZED.zones.map((x, i) => `<li ${i === ZED.sel ? 'aria-selected="true"' : ""}><span class="zk zk-${x.kind}"></span><button type="button" class="linkbtn" data-sel="${i}"><b>${esc(x.name)}</b><br><span class="small muted">${ZK[x.kind].th}${x.kind === "fence_line" ? ` · ${{ in: "ข้ามเข้า", out: "ข้ามออก", both: "ข้ามทั้งสองทาง" }[x.direction || "in"]}` : ""}${x.kind === "watch" ? ` · วนเวียนเกิน ${x.dwell_sec || CONFIG.detection.dwell_sec_default} วินาที` : ""}</span></button><span class="small ${x.enabled === false ? "muted" : ""}">${x.enabled === false ? "ปิดอยู่" : (x.kind === "privacy_mask" ? "ตลอดเวลา" : x.active_modes.map((m) => MODES[m].th).join(", "))}</span></li>`).join("")}</ul>` : `<div class="empty">${ic("square-dashed")}ยังไม่มีพื้นที่ · กดปุ่มด้านบนภาพเพื่อเพิ่ม</div>`}
      </section>
      ${z ? zedProps(z, ed) : ""}
      <section class="card"><div class="card-b stack">
        <div id="ze-state" class="small">${zedStateText()}</div>
        <div class="row"><button class="btn" type="button" data-discard ${ZED.dirty ? "" : "disabled"} style="flex:1">ยกเลิกการแก้</button>
        <button class="btn primary" type="button" data-save-zones ${ed ? "" : "disabled"} style="flex:1">${ic("lock", "sm")}บันทึก (ใส่ PIN)</button></div>
      </div></section>
    </div>
  </div>`;
}
function zedProps(z, ed) {
  const dis = ed ? "" : "disabled";
  const modeChips = z.kind === "privacy_mask" ? `<p class="small muted">บังตลอดเวลาทุกโหมด</p>` : `<div class="filters">${Object.entries(MODES).map(([k, v]) => `<button type="button" class="fbtn" data-zmode="${k}" aria-pressed="${z.active_modes.includes(k)}" ${dis}>${v.th}</button>`).join("")}</div>`;
  return `<section class="card"><div class="card-h"><span class="zk zk-${z.kind}"></span><h2>${ZK[z.kind].th}</h2></div>
    <div class="card-b stack">
      <div class="field"><label for="z-name">ชื่อ</label><input id="z-name" class="input" value="${esc(z.name)}" maxlength="64" ${dis}></div>
      ${z.kind === "fence_line" ? `<div class="field"><label>ทิศที่ถือว่าบุกรุก (ลูกศรบนภาพ)</label><div class="filters">${[["in", "ข้ามเข้าในบ้าน"], ["out", "ข้ามออก"], ["both", "ทั้งสองทาง"]].map(([k, v]) => `<button type="button" class="fbtn" data-zdir="${k}" aria-pressed="${(z.direction || "in") === k}" ${dis}>${v}</button>`).join("")}<button type="button" class="btn sm" data-zflip ${dis}>สลับด้าน</button></div></div>` : ""}
      ${z.kind === "watch" ? `<div class="field"><label for="z-dwell">ยืนวนเวียนเกินกี่วินาทีจึงน่าสงสัย</label><input id="z-dwell" class="input" type="number" min="5" max="600" placeholder="ใช้ค่ากลาง ${CONFIG.detection.dwell_sec_default}" value="${z.dwell_sec ?? ""}" ${dis}></div>` : ""}
      <div class="field"><label>ใช้ในโหมด</label>${modeChips}</div>
      <div class="sw-row" style="padding:4px 0;border:0"><div class="txt"><b>เปิดใช้พื้นที่นี้</b></div><label class="switch"><input type="checkbox" id="z-enabled" ${z.enabled !== false ? "checked" : ""} ${dis} aria-label="เปิดใช้พื้นที่นี้"><span></span></label></div>
      <div class="row" style="flex-wrap:wrap"><button class="btn sm" type="button" data-zdelv ${ed && ZED.vsel != null && z.points.length > ZK[z.kind].min ? "" : "disabled"}>${ic("x", "sm")}ลบจุดที่เลือก</button>
      <button class="btn sm" type="button" data-zdel ${dis} style="color:var(--red)">${ic("trash", "sm")}ลบพื้นที่นี้</button></div>
      <p class="mono muted" style="word-break:break-all">${z.points.map((p) => `(${p[0].toFixed(2)}, ${p[1].toFixed(2)})`).join(" ")}</p>
    </div></section>`;
}
function zedSvg() {
  let s = zoneShapes(ZED.zones, ZED.sel ?? -1);
  const z = ZED.sel != null ? ZED.zones[ZED.sel] : null;
  if (z && owner()) {
    const pts = z.points, closed = z.kind !== "fence_line";
    for (let i = 0; i < pts.length - (closed ? 0 : 1); i++) {
      const a = pts[i], b = pts[(i + 1) % pts.length];
      s += `<circle data-mi="${i}" cx="${((a[0] + b[0]) / 2) * 1600}" cy="${((a[1] + b[1]) / 2) * 900}" r="11" fill="#157A4F" stroke="#fff" stroke-width="3" class="ze-mid"/>`;
    }
    pts.forEach((p, i) => { s += `<rect data-vi="${i}" x="${p[0] * 1600 - 15}" y="${p[1] * 900 - 15}" width="30" height="30" rx="6" fill="${i === ZED.vsel ? "#F4B740" : "#fff"}" stroke="#157A4F" stroke-width="5" class="ze-v"/>`; });
  }
  return s;
}
/* แถบเครื่องมือลอยเหนือพื้นที่ที่เลือก: ลบได้ทันทีไม่ต้องเลื่อนไปหาแผงด้านข้าง */
function zedTools() {
  const z = ZED.sel != null ? ZED.zones[ZED.sel] : null;
  if (!z || !owner() || ZED.move || ZED.drag != null) return "";
  const xs = z.points.map((q) => q[0]), ys = z.points.map((q) => q[1]);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2, top = Math.min(...ys), below = top < 0.16, y = below ? Math.max(...ys) : top;
  const canDelV = ZED.vsel != null && z.points.length > ZK[z.kind].min;
  return `<div class="ze-tools ${below ? "below" : ""}" style="left:${Math.min(88, Math.max(12, cx * 100)).toFixed(2)}%;top:${(y * 100).toFixed(2)}%" role="toolbar" aria-label="จัดการ ${esc(z.name)}">
    <span class="zt-name"><span class="zk zk-${z.kind}"></span>${esc(z.name)}</span>
    ${z.kind === "fence_line" ? `<button type="button" data-ztool="flip" title="สลับด้านที่ถือว่าบุกรุก">${ic("refresh", "sm")}สลับด้าน</button>` : ""}
    ${canDelV ? `<button type="button" data-ztool="delv">${ic("x", "sm")}ลบจุด</button>` : ""}
    <button type="button" class="zt-del" data-ztool="del" aria-label="ลบ ${esc(z.name)}">${ic("trash", "sm")}ลบ</button>
  </div>`;
}
const drawZed = () => {
  const svg = document.getElementById("ze-svg"); if (svg) svg.innerHTML = zedSvg();
  const t = document.getElementById("ze-tools"); if (t) t.innerHTML = zedTools();
};
function zedDelZone() { if (ZED.sel == null) return; ZED.zones.splice(ZED.sel, 1); ZED.sel = null; ZED.vsel = null; zedDirty(); render(); }
/* กดปุ่มแล้วได้พื้นที่ขนาดมาตรฐานกลางภาพทันที แล้วค่อยลากจัดที่ */
function zedAdd(k) {
  const n = ZED.zones.filter((z) => z.kind === k).length, o = (n % 5) * 0.04;
  const points = (k === "fence_line" ? [[0.3, 0.5], [0.7, 0.5]] : [[0.35, 0.3], [0.65, 0.3], [0.65, 0.62], [0.35, 0.62]])
    .map(([x, y]) => [Math.round((x + o) * 10000) / 10000, Math.round((y + o) * 10000) / 10000]);
  ZED.zones.push({ id: null, name: `${ZK[k].th} ${n + 1}`, kind: k, points, direction: k === "fence_line" ? "in" : null, dwell_sec: null,
    active_modes: k === "watch" ? ["away"] : ["home", "away"], enabled: true });  // รั้วต้องทำงานทั้ง 2 โหมด (อยู่บ้านแจ้งผู้บุกรุกด้วย)
  ZED.sel = ZED.zones.length - 1; ZED.vsel = null; zedDirty(); render();
}
function relPt(e, el) { const r = el.getBoundingClientRect(); return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))].map((v) => Math.round(v * 10000) / 10000); }
function bindZones(root) {
  const svg = root.querySelector("#ze-svg"); if (!svg || !ZED) return;
  const ed = owner(), z = () => (ZED.sel != null ? ZED.zones[ZED.sel] : null);
  svg.onpointerdown = (e) => {
    const p = relPt(e, svg), t = e.target.closest("[data-vi],[data-mi],[data-zi]");
    if (!ed) { if (t?.dataset.zi != null) { ZED.sel = +t.dataset.zi; render(); } return; }
    if (t?.dataset.vi != null) { ZED.vsel = +t.dataset.vi; ZED.drag = ZED.vsel; svg.setPointerCapture(e.pointerId); drawZed(); }
    else if (t?.dataset.mi != null) { const i = +t.dataset.mi; z().points.splice(i + 1, 0, p); ZED.vsel = ZED.drag = i + 1; svg.setPointerCapture(e.pointerId); zedDirty(); drawZed(); }
    else if (t?.dataset.zi != null) {
      const i = +t.dataset.zi, changedSel = ZED.sel !== i;
      ZED.sel = i; ZED.vsel = null; ZED.move = { start: p, orig: clone(ZED.zones[i].points), moved: false, changedSel };
      svg.setPointerCapture(e.pointerId); svg.classList.add("moving"); drawZed();
    }
    else if (ZED.sel != null) { ZED.sel = null; ZED.vsel = null; render(); }
  };
  svg.onpointermove = (e) => {
    if (ZED.move) {
      const m = ZED.move, p = relPt(e, svg), xs = m.orig.map((q) => q[0]), ys = m.orig.map((q) => q[1]);
      const dx = Math.min(1 - Math.max(...xs), Math.max(-Math.min(...xs), p[0] - m.start[0]));
      const dy = Math.min(1 - Math.max(...ys), Math.max(-Math.min(...ys), p[1] - m.start[1]));
      if (!m.moved && Math.hypot(dx, dy) < 0.004) return; // คลิกเลือกเฉย ๆ ไม่นับว่าย้าย
      m.moved = true; z().points = m.orig.map(([x, y]) => [Math.round((x + dx) * 10000) / 10000, Math.round((y + dy) * 10000) / 10000]);
      zedDirty(); drawZed(); return;
    }
    if (ZED.drag == null) return; z().points[ZED.drag] = relPt(e, svg); zedDirty(); drawZed();
  };
  svg.onpointerup = svg.onpointercancel = () => {
    if (ZED.move) { const m = ZED.move; ZED.move = null; svg.classList.remove("moving"); if (m.moved || m.changedSel) render(); else drawZed(); return; }
    if (ZED.drag != null) { ZED.drag = null; render(); }
  };
  const cam = root.querySelector("#ze-cam"); if (cam) cam.onchange = () => {
    if (ZED.dirty && !confirm("พื้นที่ของกล้องนี้ยังไม่ได้บันทึก ทิ้งการแก้แล้วเปลี่ยนกล้อง?")) { cam.value = ZED.camId; return; }
    store.set("zedCam", +cam.value); zedInit(+cam.value); DIRTY = null; render(); };
  root.querySelectorAll("[data-add]").forEach((b) => (b.onclick = () => zedAdd(b.dataset.add)));
  const tools = root.querySelector("#ze-tools"); if (tools) tools.onclick = (e) => {
    const b = e.target.closest("[data-ztool]"); if (!b) return;
    if (b.dataset.ztool === "del") zedDelZone();
    else if (b.dataset.ztool === "delv") zedDelVertex();
    else if (b.dataset.ztool === "flip") { z().points.reverse(); zedDirty(); render(); }
  };
  root.querySelectorAll("[data-sel]").forEach((b) => (b.onclick = () => { ZED.sel = +b.dataset.sel; ZED.vsel = null; render(); }));
  const nm = root.querySelector("#z-name"); if (nm) { nm.oninput = () => { z().name = nm.value; zedDirty(); drawZed(); }; nm.onchange = () => render(); }
  root.querySelectorAll("[data-zdir]").forEach((b) => (b.onclick = () => { z().direction = b.dataset.zdir; zedDirty(); render(); }));
  const fl = root.querySelector("[data-zflip]"); if (fl) fl.onclick = () => { z().points.reverse(); zedDirty(); render(); };
  const dw = root.querySelector("#z-dwell"); if (dw) dw.onchange = () => { z().dwell_sec = dw.value ? Math.max(5, Math.min(600, +dw.value)) : null; zedDirty(); render(); };
  root.querySelectorAll("[data-zmode]").forEach((b) => (b.onclick = () => { const m = b.dataset.zmode, a = z().active_modes; z().active_modes = a.includes(m) ? a.filter((x) => x !== m) : [...a, m]; zedDirty(); render(); }));
  const en = root.querySelector("#z-enabled"); if (en) en.onchange = () => { z().enabled = en.checked; zedDirty(); render(); };
  const dv = root.querySelector("[data-zdelv]"); if (dv) dv.onclick = () => zedDelVertex();
  const dz = root.querySelector("[data-zdel]"); if (dz) dz.onclick = zedDelZone;
  const dc = root.querySelector("[data-discard]"); if (dc) dc.onclick = () => { zedInit(ZED.camId); DIRTY = null; render(); };
  const sv = root.querySelector("[data-save-zones]"); if (sv) sv.onclick = () => pinModal("บันทึกพื้นที่", "การแก้รั้วเสมือนและพื้นที่ต้องใส่ PIN · ตัวตรวจจับจะโหลดฉบับใหม่ทันที", async (pin) => {
    const r = await api(`/cameras/${ZED.camId}/zones`, { method: "PUT", body: { zones: ZED.zones, pin } });
    await loadConfig(); zedInit(ZED.camId); DIRTY = null; render();
    toast({ app: "sys", title: "บันทึกพื้นที่แล้ว", body: `ตัวตรวจจับใช้ฉบับที่ ${r.version}` });
  });
}
function zedDelVertex() { const z = ZED.zones[ZED.sel]; if (!z || ZED.vsel == null || z.points.length <= ZK[z.kind].min) return; z.points.splice(ZED.vsel, 1); ZED.vsel = null; zedDirty(); render(); }
addEventListener("keydown", (e) => {
  if (!ZED || !location.hash.startsWith("#/settings/zones") || e.target.closest?.("input,select,textarea") || document.getElementById("modal")?.innerHTML) return;
  if ((e.key === "Delete" || e.key === "Backspace") && ZED.sel != null && owner()) { e.preventDefault(); if (ZED.vsel != null) zedDelVertex(); else zedDelZone(); }
  else if (e.key === "Escape" && ZED.sel != null) { ZED.sel = null; ZED.vsel = null; render(); }
  else if (e.key.startsWith("Arrow") && ZED.sel != null && owner()) {
    e.preventDefault();
    const st = e.shiftKey ? 0.02 : 0.004, dx = e.key === "ArrowLeft" ? -st : e.key === "ArrowRight" ? st : 0, dy = e.key === "ArrowUp" ? -st : e.key === "ArrowDown" ? st : 0;
    const z = ZED.zones[ZED.sel], pts = ZED.vsel != null ? [z.points[ZED.vsel]] : z.points;
    const cx = Math.min(1 - Math.max(...pts.map((q) => q[0])), Math.max(-Math.min(...pts.map((q) => q[0])), dx));
    const cy = Math.min(1 - Math.max(...pts.map((q) => q[1])), Math.max(-Math.min(...pts.map((q) => q[1])), dy));
    pts.forEach((q) => { q[0] = Math.round((q[0] + cx) * 10000) / 10000; q[1] = Math.round((q[1] + cy) * 10000) / 10000; });
    zedDirty(); drawZed();
  }
}, true);

/* --- กล้อง: แก้ทุกตัวในร่างเดียว บันทึกด้วยปุ่มเดียว · ร่างอยู่ใน CDRAFT จึงไม่หายเมื่อหน้าวาดใหม่ --- */
let CDRAFT = null, SAMPLES = null, CTEST = {};
const camPick = (c) => ({ id: c.id, key: c.key, name: c.name, location: c.location || "", source_type: c.source_type, source_ref: c.source_ref || "",
  enabled: c.enabled, is_demo: c.is_demo, zones: c.zones || [], opts: { ...c.opts } });
const camPayload = (d) => ({ id: d.id, name: d.name.trim(), location: d.location.trim() || null, source_type: d.source_type,
  source_ref: d.source_ref.trim() || null, enabled: d.enabled, opts: d.opts });
const cdraftInit = () => { CDRAFT = CONFIG.cameras.map(camPick); CTEST = {}; };
const cdraftChanged = () => {
  if (!CDRAFT) return [];
  const orig = Object.fromEntries(CONFIG.cameras.map((c) => [c.id, JSON.stringify(camPayload(camPick(c)))]));
  return CDRAFT.filter((d) => d.id == null || orig[d.id] !== JSON.stringify(camPayload(d)));
};
const cdFind = (k) => CDRAFT.find((d) => String(d.id ?? d.key) === String(k));
const SRC_HELP = {
  demo: "ภาพจำลองในเบราว์เซอร์ ไม่ต้องตั้งค่าเพิ่ม",
  sample: "เลือกไฟล์วิดีโอหรือภาพที่วางไว้ในโฟลเดอร์ web/samples",
  url: "ลิงก์ภาพนิ่ง, MJPEG, วิดีโอ .mp4/.webm หรือสตรีม HLS .m3u8 · ระบบดูชนิดเอง",
  go2rtc: "ชื่อสตรีมที่ตั้งไว้ใน go2rtc (RTSP ของกล้องตั้งที่ go2rtc ไม่ใช่ที่นี่)",
};
function srcField(d, id, dis) {
  const t = d.source_type;
  if (t === "demo") return "";
  if (t === "sample") {
    const items = SAMPLES?.items || [];
    if (!items.length) return `<div class="field cf-wide"><label for="cr-${id}">ไฟล์ใน web/samples</label><input id="cr-${id}" class="input" data-cf="source_ref" value="${esc(d.source_ref)}" placeholder="เช่น front.mp4" maxlength="128" ${dis}><span class="small muted">${SAMPLES ? "ยังไม่มีไฟล์ในโฟลเดอร์ web/samples · วางไฟล์แล้วโหลดหน้าใหม่" : "กำลังโหลดรายชื่อไฟล์…"}</span></div>`;
    const has = items.includes(d.source_ref);
    return `<div class="field cf-wide"><label for="cr-${id}">ไฟล์ใน web/samples</label><select id="cr-${id}" class="input" data-cf="source_ref" ${dis}>
      <option value="" ${d.source_ref ? "" : "selected"}>— เลือกไฟล์ —</option>${!has && d.source_ref ? `<option value="${esc(d.source_ref)}" selected>${esc(d.source_ref)} (ไม่พบไฟล์)</option>` : ""}
      ${items.map((f) => `<option value="${esc(f)}" ${f === d.source_ref ? "selected" : ""}>${esc(f)}</option>`).join("")}</select></div>`;
  }
  const url = t === "url";
  return `<div class="field cf-wide"><label for="cr-${id}">${url ? "URL" : "ชื่อสตรีม"}</label>
    <input id="cr-${id}" class="input" data-cf="source_ref" value="${esc(d.source_ref)}" ${url ? 'type="url" inputmode="url" spellcheck="false" autocomplete="off"' : ""}
      placeholder="${url ? "http://192.168.1.20/snapshot.jpg หรือ …/live.m3u8" : "front"}" maxlength="${url ? 512 : 128}" ${dis}>
    ${url ? `<span class="small muted" data-urlhint="${id}">${urlHint(d.source_ref)}</span>` : ""}</div>`;
}
const urlHint = (u) => `${u ? `ตรวจพบ: <b>${{ hls: "สตรีม HLS", video: "วิดีโอ", image: "ภาพ", unknown: "ไม่ทราบชนิด (ลองเป็นภาพก่อน แล้วลองเป็นวิดีโอ)" }[urlKind(u)]}</b> · ` : ""}ห้ามใส่รหัสผ่านใน URL · ถ้าเปิดแดชบอร์ดผ่าน https เบราว์เซอร์จะบล็อกลิงก์ http`;
function camCard(d) {
  const id = d.id ?? d.key, own = owner(), dis = own ? "" : "disabled", o = d.opts;
  const st = d.id == null ? ["lv-NORMAL", "ยังไม่ได้บันทึก"] : !d.enabled ? ["lv-NORMAL", "ปิดใช้งาน"] : S?.cameras_online?.[d.key] ? ["lv-OK", "ออนไลน์"] : ["lv-INTRUDER", "ขาดการติดต่อ"];
  const t = CTEST[id];
  return `<section class="card cam-card" data-cform="${id}" aria-label="${esc(d.name || "กล้องใหม่")}">
    <div class="card-h"><h2>${esc(d.name || "กล้องใหม่")}</h2>${d.is_demo ? `<span class="tag test">${ic("flask", "sm")}กล้องสาธิต</span>` : ""}
      <span class="chip ${st[0]}">${st[1]}</span>
      ${own ? `<button class="btn sm ghost-danger act" type="button" data-cdel="${id}">${ic("trash", "sm")}ลบกล้อง</button>` : ""}</div>
    <div class="card-b cam-set">
      <div class="cam-side"><div class="cam-prev" data-pv="${id}">${feed(d, { badge: false })}</div>
        <div class="cam-test"><button class="btn sm" type="button" data-ctest="${id}" ${d.source_type === "demo" ? "disabled" : ""}>${ic("video", "sm")}ทดสอบภาพ</button>
          <span class="small ${t?.ok ? "ok-txt" : t?.ok === false ? "err-txt" : "muted"}" data-ctres="${id}" role="status">${t ? esc(t.msg) : d.source_type === "demo" ? "ภาพจำลองไม่ต้องทดสอบ" : ""}</span></div>
        ${d.id != null ? `<span class="small muted">รหัสสตรีม cam:${esc(d.key)}</span>` : ""}</div>
      <div class="cam-fields">
        <div class="field"><label for="cn-${id}">ชื่อกล้อง</label><input id="cn-${id}" class="input" data-cf="name" value="${esc(d.name)}" maxlength="64" required ${dis}></div>
        <div class="field"><label for="cl-${id}">ตำแหน่ง</label><input id="cl-${id}" class="input" data-cf="location" value="${esc(d.location)}" maxlength="128" ${dis}></div>
        <div class="field cf-wide"><label for="ct-${id}">แหล่งภาพ</label><select id="ct-${id}" class="input" data-cf="source_type" ${dis}>${Object.entries(SRC_TYPE).map(([k, v]) => `<option value="${k}" ${d.source_type === k ? "selected" : ""}>${v}</option>`).join("")}</select>
          <span class="small muted">${SRC_HELP[d.source_type]}</span></div>
        ${srcField(d, id, dis)}
        <fieldset class="cf-wide cam-ai"><legend>การวิเคราะห์ภาพ</legend>
          <div class="field"><label for="cf-${id}">เฟรมเข้าโมเดล <span class="unit">ต่อวินาที</span></label><input id="cf-${id}" class="input num" type="number" min="1" max="30" data-o="infer_fps" value="${o.infer_fps}" ${dis}></div>
          <div class="field"><label for="cz-${id}">ขนาดภาพเข้าโมเดล</label><select id="cz-${id}" class="input" data-o="infer_size" ${dis}>${[640, 960, 1280].map((s) => `<option value="${s}" ${o.infer_size === s ? "selected" : ""}>${s} px${s === 640 ? " (เร็ว)" : s === 1280 ? " (เห็นไกล)" : ""}</option>`).join("")}</select></div>
          <div class="field"><label for="cs-${id}">ถือว่าภาพขาดเมื่อเงียบ <span class="unit">วินาที</span></label><input id="cs-${id}" class="input num" type="number" min="10" max="300" data-o="stale_sec" value="${o.stale_sec}" ${dis}></div>
          ${d.source_type === "url" ? `<div class="field"><label for="cq-${id}">ภาพนิ่งดึงใหม่ทุก <span class="unit">วินาที</span></label><input id="cq-${id}" class="input num" type="number" min="1" max="60" data-o="refresh_sec" value="${o.refresh_sec}" ${dis}></div>` : ""}
        </fieldset>
        <div class="sw-row cf-wide"><div class="txt"><b>เปิดใช้กล้องนี้</b><span>ปิดกล้องถือเป็นการลดการป้องกัน ตอนบันทึกต้องใส่ PIN</span></div><label class="switch"><input type="checkbox" data-cf="enabled" ${d.enabled ? "checked" : ""} ${dis} aria-label="เปิดใช้กล้อง ${esc(d.name)}"><span></span></label></div>
      </div>
    </div></section>`;
}
function camSaveBar() {
  const ch = cdraftChanged(), n = ch.length, off = ch.some((d) => d.id != null && camById(d.id)?.enabled && !d.enabled);
  return `<div class="savebar" id="cam-savebar" data-on="${n > 0}">
    <span class="small sb-txt" role="status">${n ? `<b>แก้ไขแล้ว ${n} กล้อง</b> ยังไม่ได้บันทึก${off ? " · มีการปิดกล้อง ต้องใส่ PIN" : ""}` : `<span class="muted">บันทึกครบแล้ว · ตัวตรวจจับใช้ฉบับที่ ${CONFIG.version}</span>`}</span>
    <button class="btn" type="button" data-cdiscard ${n ? "" : "disabled"}>ยกเลิกการแก้</button>
    <button class="btn primary" type="button" data-csaveall ${n ? "" : "disabled"}>${off ? ic("lock", "sm") : ""}บันทึก${off ? " (ใส่ PIN)" : ""}</button></div>`;
}
function tabCameras() {
  if (!CDRAFT) cdraftInit();
  if (!SAMPLES && owner()) { SAMPLES = { items: [], loading: true }; api("/config/samples").then((r) => { SAMPLES = r; if (CDRAFT?.some((d) => d.source_type === "sample")) render(); }).catch(() => { SAMPLES = { items: [] }; }); }
  return `<div class="stack cam-list">
    ${CDRAFT.map(camCard).join("")}
    ${owner() ? `<button class="btn add-cam" type="button" data-cadd>${ic("plus", "sm")}เพิ่มกล้อง</button>
      <p class="note">${ic("info", "sm")}ระบบไม่เก็บรหัสผ่านกล้อง · กล้อง RTSP ให้ตั้งที่ go2rtc แล้วเลือกแหล่งภาพเป็น "สตรีมจาก go2rtc"</p>${camSaveBar()}` : ""}
  </div>`;
}
const camDirtyTick = () => { DIRTY = cdraftChanged().length ? "การตั้งค่ากล้องยังไม่ได้บันทึก" : null; const b = document.getElementById("cam-savebar"); if (b) { b.outerHTML = camSaveBar(); bindCamBar(document.getElementById("root")); } };
const camPreview = (k) => { const d = cdFind(k), pv = document.querySelector(`[data-pv="${k}"]`); if (d && pv) pv.innerHTML = feed(d, { badge: false }); };
function testSource(d) {
  const url = d.source_type === "sample" ? `samples/${encodeURIComponent(d.source_ref)}` : d.source_ref, t0 = performance.now();
  return new Promise((res) => {
    if (!d.source_ref) return res({ ok: false, msg: "ยังไม่ได้ใส่แหล่งภาพ" });
    if (d.source_type === "go2rtc") return res({ ok: false, msg: "ยังไม่ได้ต่อ go2rtc ทดสอบจากหน้านี้ไม่ได้" });
    const k = d.source_type === "sample" ? (IMG_RE.test(d.source_ref) ? "image" : "video") : urlKind(d.source_ref);
    const ms = () => Math.round(performance.now() - t0);
    const tryImg = () => new Promise((ok) => { const el = new Image(); el.onload = () => ok({ ok: true, msg: `ได้ภาพนิ่ง ${el.naturalWidth}×${el.naturalHeight} ใน ${ms()} มิลลิวินาที` }); el.onerror = () => ok(null); el.src = url; });
    const tryVid = (hls) => new Promise((ok) => {
      const v = document.createElement("video"); v.muted = true; v.preload = "metadata";
      const fin = (r) => { HLS_ON.get(v)?.destroy(); HLS_ON.delete(v); v.removeAttribute("src"); ok(r); };
      v.onloadedmetadata = () => fin({ ok: true, msg: `ได้${hls ? "สตรีม HLS" : "วิดีโอ"} ${v.videoWidth}×${v.videoHeight} ใน ${ms()} มิลลิวินาที` });
      v.onerror = () => fin(null);
      if (hls) attachHls(v, url).then(() => { const h = HLS_ON.get(v); if (h) h.on(window.Hls.Events.ERROR, (_, e) => { if (e.fatal) fin(null); }); else if (!v.src) fin(null); });
      else v.src = url;
    });
    const timeout = new Promise((ok) => setTimeout(() => ok({ ok: false, msg: "หมดเวลา 8 วินาที ยังไม่ได้ภาพ" }), 8000));
    const run = async () => {
      if (k === "hls") return (await tryVid(true)) || { ok: false, msg: "เปิดสตรีม HLS ไม่ได้ ตรวจ URL และเซิร์ฟเวอร์ต้องอนุญาต CORS" };
      if (k === "video") return (await tryVid(false)) || { ok: false, msg: "เล่นวิดีโอไม่ได้ ตรวจ URL หรือชนิดไฟล์ (.mp4/.webm)" };
      return (await tryImg()) || (k === "unknown" && (await tryVid(false))) || { ok: false, msg: "เปิดไม่ได้ทั้งแบบภาพและวิดีโอ ตรวจ URL หรือเครือข่าย" };
    };
    Promise.race([run(), timeout]).then(res);
  });
}
function bindCamBar(root) {
  const dc = root.querySelector("[data-cdiscard]"); if (dc) dc.onclick = () => { cdraftInit(); DIRTY = null; render(); };
  const sv = root.querySelector("[data-csaveall]"); if (sv) sv.onclick = () => {
    const ch = cdraftChanged(), bad = ch.find((d) => !d.name.trim());
    if (bad) return toast({ app: "sys", title: "บันทึกไม่ได้", body: "ทุกกล้องต้องมีชื่อ" });
    const off = ch.some((d) => d.id != null && camById(d.id)?.enabled && !d.enabled);
    const go = async (pin) => { CONFIG = await api("/cameras", { method: "PUT", body: { cameras: ch.map(camPayload), pin } }); cdraftInit(); DIRTY = null; render(); toast({ app: "sys", title: "บันทึกกล้องแล้ว", body: `ตัวตรวจจับใช้ฉบับที่ ${CONFIG.version}` }); };
    if (off) pinModal("บันทึกกล้อง", "มีการปิดกล้อง ถือเป็นการลดการป้องกัน ต้องใส่ PIN", go); else go(null).catch(showErr);
  };
}
function bindCamSettings(root) {
  if (!root.querySelector(".cam-list")) return;
  root.querySelectorAll("[data-cform]").forEach((card) => {
    const k = card.dataset.cform, d = cdFind(k); if (!d) return;
    card.querySelectorAll("[data-cf]").forEach((el) => {
      const f = el.dataset.cf, val = () => (el.type === "checkbox" ? el.checked : el.value);
      el.oninput = () => { d[f] = val(); if (f === "name") card.querySelector(".card-h h2").textContent = d.name || "กล้องใหม่"; camDirtyTick(); };
      el.onchange = () => { d[f] = val(); delete CTEST[k];
        if (f === "source_type") { d.source_ref = ""; camDirtyTick(); render(); return; }
        if (f === "source_ref" && d.source_type === "url") { const h = card.querySelector(`[data-urlhint="${k}"]`); if (h) h.innerHTML = urlHint(d.source_ref); }
        if (f === "source_ref" || f === "enabled") camPreview(k);
        const r = card.querySelector(`[data-ctres="${k}"]`); if (r) { r.className = "small muted"; r.textContent = ""; }
        camDirtyTick(); };
    });
    card.querySelectorAll("[data-o]").forEach((el) => (el.oninput = el.onchange = () => {
      const f = el.dataset.o, lim = { infer_fps: [1, 30], stale_sec: [10, 300], refresh_sec: [1, 60] }[f];
      let v = +el.value; if (lim && el.value !== "") v = Math.min(lim[1], Math.max(lim[0], Math.round(v)));
      if (el.value !== "" && !Number.isNaN(v)) d.opts[f] = v; camDirtyTick();
    }));
  });
  root.querySelectorAll("[data-ctest]").forEach((b) => (b.onclick = async () => {
    const k = b.dataset.ctest, out = root.querySelector(`[data-ctres="${k}"]`); b.disabled = true; out.className = "small muted"; out.textContent = "กำลังทดสอบ…";
    const r = await testSource(cdFind(k)); CTEST[k] = r; b.disabled = false; out.className = `small ${r.ok ? "ok-txt" : "err-txt"}`; out.textContent = r.msg;
  }));
  root.querySelectorAll("[data-cdel]").forEach((b) => (b.onclick = () => { const k = b.dataset.cdel, d = cdFind(k);
    if (d.id == null) { CDRAFT = CDRAFT.filter((x) => x !== d); camDirtyTick(); return render(); }
    pinModal("ลบกล้อง", `ลบ "${d.name}" และพื้นที่ทั้งหมดของกล้องนี้ทันที ย้อนกลับไม่ได้`, async (pin) => {
      await api(`/cameras/${d.id}`, { method: "DELETE", body: { pin } }); await loadConfig();
      CDRAFT = CDRAFT.filter((x) => x.id !== d.id); camDirtyTick(); render(); toast({ app: "sys", title: "ลบกล้องแล้ว", body: d.name }); }); }));
  const add = root.querySelector("[data-cadd]"); if (add) add.onclick = () => {
    const n = CDRAFT.filter((d) => d.id == null).length + 1;
    CDRAFT.push({ id: null, key: `new${Date.now()}`, name: `กล้องใหม่ ${n}`, location: "", source_type: "url", source_ref: "", enabled: true, is_demo: false, zones: [],
      opts: { infer_fps: 5, infer_size: 640, stale_sec: 30, refresh_sec: 2 } });
    camDirtyTick(); render();
    const cards = document.querySelectorAll("[data-cform]"), el = cards[cards.length - 1];
    el?.scrollIntoView({ block: "center" }); el?.querySelector('[data-cf="name"]')?.select();
  };
  bindCamBar(root);
}

/* --- การตรวจจับ --- */
const OBJ_TH = { person: "บุคคลทั่วไป", helmet: "หมวกนิรภัย", face_covered: "ใบหน้าที่มีสิ่งปิดบัง", delivery_item: "กล่องพัสดุ/ถุงอาหาร", motorcycle: "รถจักรยานยนต์" };
const DET_FIELDS = [
  ["dwell_sec_default", "ยืนวนเวียนเกินกี่วินาทีจึงน่าสงสัย", "วินาที", 10, 600, 5, "ค่ากลางของพื้นที่เฝ้าระวัง (ตั้งแยกรายพื้นที่ได้)"],
  ["siren_delay_sec", "หน่วงก่อนเปิดไซเรนภายนอก", "วินาที", 10, 180, 5, "เล่มกำหนด 30 วินาที · ยกเลิกได้ด้วย PIN ระหว่างนับถอยหลัง"],
  ["vlm_timeout_sec", "รอผล VLM นานสุด", "วินาที", 3, 25, 1, "ต้องน้อยกว่าเวลาหน่วงไซเรน · VLM ไม่ตอบ = ถือเป็นผู้บุกรุก"],
  ["min_confidence", "ความมั่นใจขั้นต่ำของตัวตรวจจับ", "", 0.2, 0.95, 0.05, "สูงขึ้น = แจ้งผิดน้อยลง แต่อาจพลาดคนที่อยู่ไกลหรือมืด"],
  ["confirm_frames", "ต้องเห็นต่อเนื่องกี่เฟรมจึงยืนยัน", "เฟรม", 1, 30, 1, "กันไฟหน้ารถหรือแมลงที่ผ่านแค่เฟรมเดียว"],
  ["siren_max_sec", "ไซเรนดับเองเมื่อครบ", "วินาที", 30, 600, 10, "ไม่ขึ้นกับคำสั่งปิด"],
];
function tabDetection() {
  const d = CONFIG.detection, dis = owner() ? "" : "disabled";
  return `<section class="card"><div class="card-h"><h2>ค่าการตรวจจับ</h2><span class="act small muted">ตัวตรวจจับใช้ฉบับที่ ${CONFIG.version}</span></div>
    <form class="card-b stack" id="det-form">
      ${DET_FIELDS.map(([k, label, unit, min, max, step, help]) => `<div class="det-row"><div><label for="d-${k}"><b>${label}</b></label><p class="small muted">${help}</p></div>
        <div class="det-ctl"><input type="range" id="d-${k}-r" min="${min}" max="${max}" step="${step}" value="${d[k]}" data-mirror="d-${k}" ${dis} aria-label="${label}">
        <input id="d-${k}" class="input num" type="number" min="${min}" max="${max}" step="${step}" value="${d[k]}" data-mirror="d-${k}-r" ${dis}><span class="small muted">${unit}</span></div></div>`).join("")}
      <fieldset class="cam-ai det-model"><legend>ตัวตรวจจับ (ส่งให้ pipeline)</legend>
        <div class="field"><label for="d-model">โมเดล</label><select id="d-model" class="input" ${dis}>${[["yolo11n", "YOLO11n (เร็วสุด)"], ["yolo11s", "YOLO11s"], ["yolo11m", "YOLO11m (แม่นสุด)"]].map(([k, v]) => `<option value="${k}" ${d.model === k ? "selected" : ""}>${v}</option>`).join("")}</select></div>
        <div class="field"><label for="d-iou">ตัดกรอบซ้อน (IoU)</label><input id="d-iou" class="input num" type="number" min="0.2" max="0.9" step="0.05" value="${d.iou}" ${dis}></div>
        <div class="field"><label for="d-cool">คนเดิมไม่สร้างเหตุซ้ำภายใน <span class="unit">วินาที</span></label><input id="d-cool" class="input num" type="number" min="0" max="600" step="5" value="${d.track_cooldown_sec}" ${dis}></div>
      </fieldset>
      <fieldset class="cam-ai"><legend>วัตถุที่ตรวจจับ (เล่ม 1.3.2 ข้อ 3)</legend>
        <div class="filters">${Object.entries(OBJ_TH).map(([k, v]) => `<button type="button" class="fbtn" data-cls="${k}" aria-pressed="${(d.classes || []).includes(k)}" ${dis || (k === "person" ? "disabled" : "")}>${v}</button>`).join("")}</div>
      </fieldset>
      <p class="note">${ic("info", "sm")}ค่าตัวตรวจจับส่งให้ pipeline ทาง /internal/config ทุกครั้งที่บันทึก · ต้องตรวจจับบุคคลเสมอ</p>
      ${owner() ? `<div><button class="btn primary" type="submit">${ic("lock", "sm")}บันทึก (ใส่ PIN)</button></div>` : ""}
    </form></section>`;
}
function bindDetection(root) {
  root.querySelectorAll("[data-mirror]").forEach((el) => (el.oninput = () => { const o = root.querySelector("#" + el.dataset.mirror); if (o) o.value = el.value; DIRTY = "ค่าการตรวจจับยังไม่ได้บันทึก"; }));
  root.querySelectorAll("[data-cls]").forEach((b) => (b.onclick = () => { b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") !== "true"); DIRTY = "ค่าการตรวจจับยังไม่ได้บันทึก"; }));
  const f = root.querySelector("#det-form"); if (f) f.onsubmit = (e) => { e.preventDefault();
    const body = Object.fromEntries(DET_FIELDS.map(([k]) => [k, +root.querySelector(`#d-${k}`).value]));
    const classes = [...root.querySelectorAll("[data-cls]")].filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.dataset.cls);
    Object.assign(body, { model: root.querySelector("#d-model").value, iou: +root.querySelector("#d-iou").value, track_cooldown_sec: +root.querySelector("#d-cool").value, classes });
    pinModal("บันทึกค่าการตรวจจับ", "ค่าการตรวจจับมีผลกับการแจ้งเตือน ต้องใส่ PIN", async (pin) => { await api("/settings/detection", { method: "PUT", body: { ...body, pin } }); DIRTY = null; await loadConfig(); render(); toast({ app: "sys", title: "บันทึกค่าการตรวจจับแล้ว", body: `ฉบับที่ ${CONFIG.version}` }); }); };
}

/* --- ตารางโหมด --- */
let SDRAFT = null;
function modeAt(rules, d, h) {
  for (let back = 0; back < 7 * 24; back++) {
    const t = d * 24 + h - back, dd = ((Math.floor(t / 24) % 7) + 7) % 7, hh = ((t % 24) + 24) % 24;
    const r = rules.filter((x) => x.enabled && x.days.includes(dd) && +x.start.slice(0, 2) === hh).sort((a, b) => b.start.localeCompare(a.start))[0];
    if (r) return r.mode;
  }
  return null;
}
function tabSchedule() {
  if (!SCHED) return `<div class="loading">กำลังโหลด…</div>`;
  if (!SDRAFT) SDRAFT = clone(SCHED.rules);
  const dis = owner() ? "" : "disabled", cls = { away: "a", home: "" };
  return `<div class="stack"><section class="card"><div class="card-h"><h2>ภาพรวมสัปดาห์</h2><span class="act small muted">${SCHED.next ? `รอบถัดไป ${fDay(SCHED.next.at)} ${fHM(SCHED.next.at)} → ${MODES[SCHED.next.mode].th}` : "ไม่มีรอบที่ตั้งไว้"}</span></div>
      <div class="card-b stack"><div class="week"><span></span>${Array.from({ length: 24 }, (_, h) => `<span class="h">${h % 3 === 0 ? String(h).padStart(2, "0") : ""}</span>`).join("")}
        ${DAYS.map((d, k) => `<span class="d">${d}</span>${Array.from({ length: 24 }, (_, h) => { const m = modeAt(SDRAFT, k, h); return `<i class="${cls[m] ?? ""}" title="${d} ${h}:00 ${m ? MODES[m].th : ""}"></i>`; }).join("")}`).join("")}</div>
        <div class="legend"><span><i style="background:color-mix(in srgb,var(--amber) 45%,var(--surface))"></i>ไม่อยู่บ้าน</span><span><i style="background:var(--grey-tint)"></i>อยู่บ้าน</span></div>
        <p class="note">${ic("info", "sm")}เปลี่ยนโหมดเฉพาะตอนถึงเวลาเริ่ม ถ้าเปลี่ยนเองระหว่างช่วง โหมดที่ตั้งเองจะอยู่จนถึงรอบเปลี่ยนถัดไป</p></div></section>
    <section class="card"><div class="card-h"><h2>กฎเปลี่ยนโหมด</h2>${owner() ? `<button class="btn sm act" type="button" data-radd>${ic("plus", "sm")}เพิ่มกฎ</button>` : ""}</div>
      <div class="card-b stack">${SDRAFT.length ? SDRAFT.map((r, i) => `<div class="rule-row">
        <input class="input num" type="time" value="${r.start}" data-rstart="${i}" aria-label="เวลาเริ่ม" ${dis}>
        <select class="input" data-rmode="${i}" aria-label="โหมด" ${dis}>${Object.entries(MODES).map(([k, v]) => `<option value="${k}" ${r.mode === k ? "selected" : ""}>${v.th}</option>`).join("")}</select>
        <div class="filters">${DAYS.map((d, k) => `<button type="button" class="fbtn day" data-rday="${i}:${k}" aria-pressed="${r.days.includes(k)}" ${dis}>${d}</button>`).join("")}</div>
        <label class="switch"><input type="checkbox" data-ren="${i}" ${r.enabled ? "checked" : ""} ${dis} aria-label="เปิดใช้กฎนี้"><span></span></label>
        ${owner() ? `<button class="iconbtn" type="button" data-rdel="${i}" aria-label="ลบกฎ">${ic("trash", "sm")}</button>` : ""}</div>`).join("") : `<div class="empty">${ic("clock")}ยังไม่มีกฎ · โหมดจะเปลี่ยนเฉพาะเมื่อกดเอง</div>`}
        ${owner() ? `<div class="row"><button class="btn" type="button" data-rreset>ยกเลิกการแก้</button><button class="btn primary" type="button" data-rsave>${ic("lock", "sm")}บันทึก (ใส่ PIN)</button></div>` : ""}</div></section></div>`;
}
function bindSchedule(root) {
  const dirty = () => { DIRTY = "ตารางโหมดยังไม่ได้บันทึก"; };
  root.querySelectorAll("[data-rstart]").forEach((el) => (el.onchange = () => { SDRAFT[+el.dataset.rstart].start = el.value; dirty(); render(); }));
  root.querySelectorAll("[data-rmode]").forEach((el) => (el.onchange = () => { SDRAFT[+el.dataset.rmode].mode = el.value; dirty(); render(); }));
  root.querySelectorAll("[data-rday]").forEach((el) => (el.onclick = () => { const [i, k] = el.dataset.rday.split(":").map(Number), r = SDRAFT[i]; r.days = r.days.includes(k) ? r.days.filter((x) => x !== k) : [...r.days, k].sort(); dirty(); render(); }));
  root.querySelectorAll("[data-ren]").forEach((el) => (el.onchange = () => { SDRAFT[+el.dataset.ren].enabled = el.checked; dirty(); render(); }));
  root.querySelectorAll("[data-rdel]").forEach((el) => (el.onclick = () => { SDRAFT.splice(+el.dataset.rdel, 1); dirty(); render(); }));
  const add = root.querySelector("[data-radd]"); if (add) add.onclick = () => { SDRAFT.push({ mode: "away", days: [0, 1, 2, 3, 4, 5, 6], start: "22:00", enabled: true }); dirty(); render(); };
  const rs = root.querySelector("[data-rreset]"); if (rs) rs.onclick = () => { SDRAFT = null; DIRTY = null; render(); };
  const sv = root.querySelector("[data-rsave]"); if (sv) sv.onclick = () => {
    if (SDRAFT.some((r) => !r.days.length)) return toast({ app: "sys", title: "บันทึกไม่ได้", body: "ทุกกฎต้องเลือกอย่างน้อย 1 วัน" });
    pinModal("บันทึกตารางโหมด", "ตารางที่เปลี่ยนเป็นอยู่บ้านเองได้ถือเป็นการลดการป้องกัน ต้องใส่ PIN", async (pin) => { SCHED = await api("/schedules", { method: "PUT", body: { rules: SDRAFT, pin } }); SDRAFT = null; DIRTY = null; render(); toast({ app: "sys", title: "บันทึกตารางโหมดแล้ว", body: "" }); });
  };
}

/* --- การแจ้งเตือน --- */
function tabNotify() {
  const n = NOTIFY; if (!n) return `<div class="loading">กำลังโหลด…</div>`;
  const own = owner(), det = CONFIG?.detection || {};
  return `${gTiles([["LINE", n.line_enabled ? "เปิดอยู่" : "ปิดอยู่", n.line_configured ? "ตั้งค่า token แล้ว" : "ตอนนี้จำลองการส่ง", n.line_enabled ? "ok" : "red"],
      ["โควตาเดือนนี้", `${n.line_quota.used}/${n.line_quota.limit}`, `กันส่งรัวไม่เกิน ${n.line_max_per_hour ?? 10} ข้อความ/ชม.`, n.line_quota.used >= n.line_quota.limit ? "red" : ""],
      ["ไซเรนอัตโนมัติ", `${det.siren_delay_sec ?? 30} วิ`, "เฉพาะผู้บุกรุก · โหมดไม่อยู่บ้าน · ยกเลิกได้ด้วย PIN"]])}
  <div class="grid-2">
    <section class="card"><div class="card-h">${ic("message")}<h2>แจ้งเตือน LINE</h2><span class="act chip ${n.line_configured ? "lv-OK" : "lv-NORMAL"}">${n.line_configured ? "ตั้งค่าแล้ว" : "จำลองการส่ง"}</span></div>
      <div class="card-b">
        <div class="sw-row"><div class="txt"><b>ส่งเข้า LINE</b><span>LINE เป็นช่องทางแจ้งเตือนเดียว ปิดแล้วจะไม่มีแจ้งเตือนเข้ามือถือ · ปิดต้องใส่ PIN</span></div><label class="switch"><input type="checkbox" id="sw-line" ${n.line_enabled ? "checked" : ""} ${own ? "" : "disabled"} aria-label="ส่งเข้า LINE"><span></span></label></div>
        ${own ? `<div class="sw-row"><div class="txt"><b>ทดสอบส่ง</b><span>ส่งจริง 1 ข้อความ (นับโควตา) · ไม่มี token = จำลอง</span></div><button class="btn sm" type="button" data-ntest="line">${ic("send", "sm")}ทดสอบ LINE</button></div>` : ""}
        <div class="sw-row" style="display:block">${quotaBar(n.line_quota)}<p class="small muted" style="margin-top:6px">กันส่งรัวไม่เกิน ${n.line_max_per_hour ?? 10} ข้อความต่อชั่วโมง</p>${n.line_quota.used >= n.line_quota.limit ? `<p class="small" style="color:var(--red);margin-top:4px">${ic("info", "sm")} โควตาเต็มแล้ว ระบบส่ง LINE ไม่ได้จนกว่าจะเริ่มเดือนใหม่</p>` : ""}</div>
        <p class="note">${ic("info", "sm")}ตั้งค่า token ที่ไฟล์ env/api.env บนเครื่องแม่ข่าย (ไม่เก็บในฐานข้อมูล)</p>
      </div></section>
    <section class="card"><div class="card-h">${ic("bell")}<h2>ส่งเมื่อไร (ตามเล่มบทที่ 1)</h2></div>
      <div class="tbl-wrap"><table class="tbl"><thead><tr><th>ระดับ</th><th>ไม่อยู่บ้าน</th><th>อยู่บ้าน</th></tr></thead><tbody>
        <tr><td>ปกติ (ส่งของ, เดินผ่าน)</td><td>บันทึกอย่างเดียว</td><td>บันทึกอย่างเดียว</td></tr>
        <tr><td>น่าสงสัย (วนเวียน, หมวก/ปิดหน้า)</td><td>LINE + ไฟ LED กล้อง</td><td>บันทึกอย่างเดียว</td></tr>
        <tr><td>ผู้บุกรุก (ปีน/ข้ามรั้ว)</td><td>LED ทันที → รอ VLM → LINE → ไซเรนหลัง 30 วิ</td><td>LED + LINE ไม่เปิดไซเรน</td></tr>
        <tr><td>ระบบขัดข้อง (กล้องหลุด/ถูกบัง, เครื่องแม่ข่ายกลับมา)</td><td>LINE</td><td>LINE</td></tr>
      </tbody></table></div></section>
  </div>
  ${notifyMoreCards()}`;
}

/* --- ผู้ใช้ --- */
function tabUsers() {
  if (!owner()) return "";
  if (!USERS) return `<div class="loading">กำลังโหลด…</div>`;
  const R = { owner: "เจ้าของ", member: "สมาชิก", viewer: "ผู้ชม (เห็นเฉพาะฉากทดสอบ)" };
  return `<div class="stack"><section class="card"><div class="card-h"><h2>ผู้ใช้</h2><span class="act small muted">${USERS.length} บัญชี</span></div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>ชื่อ</th><th>ชื่อผู้ใช้</th><th>บทบาท</th><th>PIN</th><th>เปิดใช้</th></tr></thead><tbody>
      ${USERS.map((u) => `<tr><td class="t">${esc(u.display_name)}</td><td class="mono">${esc(u.username)}</td><td>${R[u.role]}</td><td>${u.has_pin ? "ตั้งแล้ว" : `<span class="muted">–</span>`}</td>
        <td><label class="switch"><input type="checkbox" data-uact="${u.id}" ${u.active ? "checked" : ""} ${u.id === ME.id ? "disabled" : ""} aria-label="เปิดใช้ ${esc(u.username)}"><span></span></label></td></tr>`).join("")}
    </tbody></table></div></section>
    <section class="card"><div class="card-h"><h2>เพิ่มผู้ใช้</h2></div><form class="card-b stack" id="u-form">
      <div class="grid-2" style="gap:12px">
        <div class="field"><label for="u-name">ชื่อที่แสดง</label><input id="u-name" class="input" required maxlength="64"></div>
        <div class="field"><label for="u-user">ชื่อผู้ใช้ (a-z, 0-9)</label><input id="u-user" class="input" required pattern="[a-z0-9_.]{3,32}" autocomplete="off"></div>
        <div class="field"><label for="u-role">บทบาท</label><select id="u-role" class="input"><option value="member">สมาชิก (เปลี่ยนโหมด/ปิดไซเรนได้ด้วย PIN)</option><option value="viewer">ผู้ชม (ดูได้อย่างเดียว)</option></select></div>
        <div class="field"><label for="u-pass">รหัสผ่าน (อย่างน้อย 10 ตัว)</label><input id="u-pass" class="input" type="password" minlength="10" required autocomplete="new-password"></div>
        <div class="field"><label for="u-pin">PIN ของสมาชิก (6 หลัก ห้ามเลขเรียงหรือซ้ำ)</label><input id="u-pin" class="input num" inputmode="numeric" pattern="\\d{6}" maxlength="6" autocomplete="off"></div>
      </div>
      <div><button class="btn primary" type="submit">${ic("lock", "sm")}เพิ่มผู้ใช้ (ใส่ PIN ของคุณ)</button></div>
    </form></section></div>`;
}
function bindUsers(root) {
  root.querySelectorAll("[data-uact]").forEach((el) => (el.onchange = () => { const on = el.checked; el.checked = !on;
    pinModal(on ? "เปิดใช้บัญชี" : "ปิดบัญชี", "การจัดการผู้ใช้ต้องใส่ PIN", async (pin) => { await api(`/users/${el.dataset.uact}`, { method: "PUT", body: { active: on, pin } }); USERS = (await api("/users")).items; render(); }); }));
  const f = root.querySelector("#u-form"); if (f) f.onsubmit = (e) => { e.preventDefault();
    const body = { display_name: f.querySelector("#u-name").value, username: f.querySelector("#u-user").value, role: f.querySelector("#u-role").value, password: f.querySelector("#u-pass").value, new_pin: f.querySelector("#u-pin").value || null };
    pinModal("เพิ่มผู้ใช้", "ยืนยันด้วย PIN ของคุณ", async (pin) => { await api("/users", { method: "POST", body: { ...body, pin } }); USERS = (await api("/users")).items; render(); toast({ app: "sys", title: "เพิ่มผู้ใช้แล้ว", body: body.display_name }); }); };
}

/* --- ระบบ: watchdog + บันทึกการแก้ไข (เจ้าของบ้านเท่านั้น) --- */
let WD = null, WDRAFT = null, AUDIT = null, AGROUP = "";
const loadWatchdog = async () => { WD = await api("/watchdog"); };
const loadAudit = async (more) => {
  const before = more && AUDIT?.items.length ? `&before=${AUDIT.items[AUDIT.items.length - 1].id}` : "";
  const r = await api(`/audit?limit=40${AGROUP ? `&group=${AGROUP}` : ""}${before}`);
  AUDIT = more && AUDIT ? { items: [...AUDIT.items, ...r.items], has_more: r.has_more } : r;
};
const WD_GROUPS = [["camera", "กล้อง"], ["pipeline", "ตัวตรวจจับ (YOLO)"], ["vlm", "ตัวยืนยันภาพ (VLM)"], ["esp32", "ตู้ควบคุม ESP32"]];
const WD_STATUS = { simulated: ["lv-NORMAL", "จำลอง"], no_executor: ["lv-SUSPICIOUS", "ยังไม่มีตัวรับคำสั่ง"], sent: ["lv-OK", "ส่งคำสั่งแล้ว"], skipped_limit: ["lv-INTRUDER", "หยุดรีสตาร์ทเอง"] };
const wdLabel = (comp) => WD?.components.find((c) => c.component === comp)?.label || (comp.startsWith("cam:") ? camByKey(comp.slice(4))?.name || comp : comp);
const fWhen = (iso) => `${fDay(iso)} ${fHM(iso)}`;
const fSec = (s) => (s == null ? "–" : s < 90 ? `${s} วินาที` : s < 5400 ? `${Math.round(s / 60)} นาที` : `${Math.round(s / 3600)} ชั่วโมง`);
const AUD_ACT = {
  login: "เข้าสู่ระบบ", "auth.login_fail": "เข้าสู่ระบบไม่สำเร็จ", "auth.password_fail": "ใส่รหัสผ่านเดิมผิด", "auth.password_change": "เปลี่ยนรหัสผ่าน",
  "auth.pin_fail": "ใส่ PIN ผิด", "auth.lockout": "ล็อก PIN ชั่วคราว", "camera.add": "เพิ่มกล้อง", "camera.update": "แก้ไขกล้อง", "camera.delete": "ลบกล้อง",
  "zone.update": "แก้ไขพื้นที่", "settings.update": "แก้ไขการตั้งค่า", "schedule.update": "แก้ตารางโหมด", "mode.change": "เปลี่ยนโหมด", "siren.silence": "ปิดไซเรน",
  "incident.ack": "รับทราบเหตุการณ์", "incident.resolve": "ปิดเหตุการณ์", "incident.feedback": "ระบุผลตรวจสอบ", "user.create": "เพิ่มผู้ใช้", "user.update": "แก้ไขผู้ใช้",
  "report.export": "ส่งออกรายงาน", "watchdog.update": "ตั้งค่า watchdog", "watchdog.restart": "สั่งรีสตาร์ท",
};
const PIN_FOR = { "mode.home": "เปลี่ยนเป็นอยู่บ้าน", "siren.silence": "ปิดไซเรน", "camera.disable": "ปิดกล้อง", "camera.delete": "ลบกล้อง", "zone.update": "บันทึกพื้นที่",
  "detection.update": "ค่าการตรวจจับ", "schedule.update": "ตารางโหมด", "user.create": "เพิ่มผู้ใช้", "user.update": "แก้ไขผู้ใช้", "watchdog.disable": "ปิด watchdog", "watchdog.restart": "สั่งรีสตาร์ท", pin: "PIN" };
const AUD_GROUPS = [["", "ทั้งหมด"], ["auth", "การเข้าใช้"], ["mode", "โหมด"], ["siren", "ไซเรน"], ["incident", "เหตุการณ์"], ["camera", "กล้อง"], ["zone", "พื้นที่"], ["settings", "ค่าระบบ"], ["user", "ผู้ใช้"], ["watchdog", "watchdog"]];
function audDetail(a) {
  const m = a.meta || {}, t = a.target;
  switch (a.action) {
    case "mode.change": return `${MODES[m.from]?.th || m.from || "?"} → ${MODES[t]?.th || t}`;
    case "camera.update": return `${camByKey(t)?.name || t}${m.enabled === false ? " · ปิดใช้งาน" : ""}`;
    case "camera.add": case "camera.delete": return camByKey(t)?.name || t;
    case "zone.update": return `${camByKey(t)?.name || t} · ${m.count} พื้นที่`;
    case "incident.ack": case "incident.resolve": return `เหตุการณ์ #${t}`;
    case "incident.feedback": return `เหตุการณ์ #${t} · ${m.verdict === "false_positive" ? "แจ้งผิด" : m.verdict === "true_positive" ? "ถูกต้อง" : m.verdict || ""}`;
    case "auth.pin_fail": return `ตอน${PIN_FOR[t] || t || ""}`;
    case "auth.lockout": return "ใส่ PIN ผิดหลายครั้ง";
    case "user.create": return `${t} · ${{ member: "สมาชิก", viewer: "ผู้ชม", owner: "เจ้าของ" }[m.role] || m.role}`;
    case "user.update": return `${t}${m.active === false ? " · ปิดบัญชี" : m.active === true ? " · เปิดบัญชี" : ""}`;
    case "settings.update": return t === "detection" ? "ค่าการตรวจจับ" : t === "line_enabled" ? `ส่ง LINE: ${m.value ? "เปิด" : "ปิด"}` : t || "";
    case "schedule.update": return `${m.rules} กฎ`;
    case "report.export": return `ย้อนหลัง ${m.days} วัน`;
    case "watchdog.restart": return wdLabel(t);
    case "watchdog.update": return m.enabled === false ? "ปิด watchdog" : `รอ ${fSec(m.after_sec)} · สูงสุด ${m.max_per_hour} ครั้ง/ชม.`;
    default: return m.deleted_user ? `บัญชีที่ลบแล้ว: ${m.deleted_user}` : t || "";
  }
}
function tabSystem() {
  if (!owner()) return "";
  if (!WD || !AUDIT) return `<div class="loading">กำลังโหลด…</div>`;
  if (!WDRAFT) WDRAFT = clone(WD.config);
  const d = WDRAFT, changed = JSON.stringify(d) !== JSON.stringify(WD.config);
  const reducing = (WD.config.enabled && !d.enabled) || Object.entries(d.targets).some(([k, v]) => WD.config.targets[k] && !v);
  const execNote = WD.executor === "simulated" ? "โหมดสาธิต: ระบบบันทึกคำขอรีสตาร์ทไว้ แต่ไม่ได้สั่งอุปกรณ์จริง" : "ยังไม่ได้ต่อตัวรับคำสั่ง (MQTT ไปตู้ควบคุม, Docker สำหรับตัวตรวจจับ) ระบบจึงบันทึกคำขอไว้เท่านั้น";
  const stateChip = (c) => c.state === "ok" ? `<span class="chip lv-OK">ปกติ</span>` : c.state === "bad" ? `<span class="chip lv-INTRUDER">เงียบ ${fSec(c.bad_for_s)}</span>` : `<span class="chip lv-NORMAL">ยังไม่เคยติดต่อ</span>`;
  return `<div class="stack sys">${sysPrefsCard()}
    <section class="card"><div class="card-h"><h2>Watchdog รีสตาร์ทอัตโนมัติ</h2><span class="chip act ${WD.config.enabled ? "lv-OK" : "lv-NORMAL"}">${WD.config.enabled ? "เปิดอยู่" : "ปิดอยู่"}</span></div>
      <div class="card-b stack">
        <p class="note">${ic("info", "sm")}${execNote}</p>
        <div class="sw-row" style="border:0;padding:0"><div class="txt"><b>รีสตาร์ทเองเมื่ออุปกรณ์ค้าง</b><span>ปิดแล้วอุปกรณ์ที่ค้างจะไม่มีใครกู้จนกว่าจะมีคนมาดู · ปิดต้องใส่ PIN</span></div>
          <label class="switch"><input type="checkbox" data-wd="enabled" ${d.enabled ? "checked" : ""} aria-label="เปิด watchdog"><span></span></label></div>
        <div class="wd-grid">
          <div class="field"><label for="wd-after">รีสตาร์ทเมื่อเงียบนานเกิน</label><select id="wd-after" class="input" data-wd="after_sec">${[60, 120, 300, 600, 1800].map((s) => `<option value="${s}" ${d.after_sec === s ? "selected" : ""}>${fSec(s)}</option>`).join("")}</select></div>
          <div class="field"><label for="wd-max">รีสตาร์ทเองได้ไม่เกิน <span class="unit">ครั้งต่อชั่วโมงต่ออุปกรณ์</span></label><input id="wd-max" class="input num" type="number" min="1" max="10" data-wd="max_per_hour" value="${d.max_per_hour}"></div>
        </div>
        <div class="field"><label>ใช้กับ</label><div class="filters">${WD_GROUPS.map(([k, v]) => `<button type="button" class="fbtn" data-wdt="${k}" aria-pressed="${!!d.targets[k]}">${v}</button>`).join("")}</div>
          <span class="small muted">ครบจำนวนครั้งแล้วระบบหยุดรีสตาร์ทเอง และบันทึกให้คนตรวจแทน กันอุปกรณ์รีสตาร์ทวนไม่จบ</span></div>
        <div class="row"><button class="btn" type="button" data-wdreset ${changed ? "" : "disabled"}>ยกเลิกการแก้</button>
          <button class="btn primary" type="button" data-wdsave ${changed ? "" : "disabled"}>${reducing ? ic("lock", "sm") : ""}บันทึก${reducing ? " (ใส่ PIN)" : ""}</button></div>
      </div></section>
    <section class="card"><div class="card-h"><h2>อุปกรณ์และบริการ</h2><span class="act small muted">รีสตาร์ทด้วยตัวเองต้องใส่ PIN</span></div>
      <div class="tbl-wrap"><table class="tbl"><thead><tr><th>อุปกรณ์</th><th>สถานะ</th><th>ติดต่อล่าสุด</th><th>รีสตาร์ทเองใน 1 ชม.</th><th>รีสตาร์ทล่าสุด</th><th><span class="sr">สั่งงาน</span></th></tr></thead><tbody>
        ${WD.components.map((c) => `<tr><td class="t">${esc(c.label)}<br><span class="small muted mono">${esc(c.component)}</span></td><td>${stateChip(c)}</td>
          <td class="num">${c.age_s == null ? "–" : `${fSec(c.age_s)}ที่แล้ว`}</td><td class="num">${c.restarts_last_hour} / ${WD.config.max_per_hour}</td>
          <td>${c.last_restart ? fWhen(c.last_restart) : `<span class="muted">–</span>`}</td>
          <td><button class="btn sm" type="button" data-wdrestart="${esc(c.component)}">${ic("refresh", "sm")}รีสตาร์ท</button></td></tr>`).join("")}
      </tbody></table></div></section>
    <section class="card"><div class="card-h"><h2>ประวัติรีสตาร์ท</h2><span class="act small muted">${WD.log.length ? `${WD.log.length} ครั้งล่าสุด` : ""}</span></div>
      ${WD.log.length ? `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>เวลา</th><th>อุปกรณ์</th><th>สั่งโดย</th><th>ผล</th><th>สาเหตุ</th></tr></thead><tbody>
        ${WD.log.map((r) => `<tr><td class="num nowrap">${fWhen(r.ts)}</td><td>${esc(wdLabel(r.component))}</td><td>${r.kind === "auto" ? "watchdog" : esc(r.by || "ผู้ใช้")}</td>
          <td><span class="chip ${WD_STATUS[r.status]?.[0] || "lv-NORMAL"}">${WD_STATUS[r.status]?.[1] || esc(r.status)}</span></td><td class="small">${esc(r.reason || "")}</td></tr>`).join("")}
      </tbody></table></div>` : `<div class="empty">${ic("clock")}ยังไม่เคยรีสตาร์ท</div>`}</section>
    <section class="card"><div class="card-h"><h2>บันทึกการแก้ไข</h2><span class="act small muted">ใครทำอะไร เมื่อไร</span></div>
      <div class="filters" role="group" aria-label="กรองตามหมวด">${AUD_GROUPS.map(([k, v]) => `<button type="button" class="fbtn" data-agroup="${k}" aria-pressed="${AGROUP === k}">${v}</button>`).join("")}</div>
      ${AUDIT.items.length ? `<div class="tbl-wrap"><table class="tbl audit"><thead><tr><th>เวลา</th><th>ผู้ใช้</th><th>การกระทำ</th><th>รายละเอียด</th><th>IP</th></tr></thead><tbody>
        ${AUDIT.items.map((a) => `<tr${/fail|lockout/.test(a.action) ? ' class="warn-row"' : ""}><td class="num nowrap">${fWhen(a.ts)}</td><td>${a.user ? esc(a.user) : `<span class="muted">${a.meta?.deleted_user ? "บัญชีที่ลบแล้ว" : "ระบบ"}</span>`}</td>
          <td class="t">${AUD_ACT[a.action] || esc(a.action)}</td><td>${esc(audDetail(a))}</td><td class="mono small muted">${esc(a.ip || "")}</td></tr>`).join("")}
      </tbody></table></div>
      ${AUDIT.has_more ? `<div class="card-b"><button class="btn" type="button" data-amore>โหลดเพิ่ม</button></div>` : ""}` : `<div class="empty">${ic("clock")}ยังไม่มีบันทึกในหมวดนี้</div>`}
    </section>
  </div>`;
}
function bindSystem(root) {
  if (!root.querySelector(".sys")) return;
  const dirty = () => { DIRTY = JSON.stringify(WDRAFT) !== JSON.stringify(WD.config) ? "ค่า watchdog ยังไม่ได้บันทึก" : null; };
  root.querySelectorAll("[data-wd]").forEach((el) => (el.onchange = () => {
    const k = el.dataset.wd; WDRAFT[k] = el.type === "checkbox" ? el.checked : Math.min(+el.max || 1e9, Math.max(+el.min || 0, Math.round(+el.value) || 1)); dirty(); render(); }));
  root.querySelectorAll("[data-wdt]").forEach((b) => (b.onclick = () => { const k = b.dataset.wdt; WDRAFT.targets[k] = !WDRAFT.targets[k]; dirty(); render(); }));
  const rs = root.querySelector("[data-wdreset]"); if (rs) rs.onclick = () => { WDRAFT = null; DIRTY = null; render(); };
  const sv = root.querySelector("[data-wdsave]"); if (sv) sv.onclick = () => {
    const reducing = (WD.config.enabled && !WDRAFT.enabled) || Object.entries(WDRAFT.targets).some(([k, v]) => WD.config.targets[k] && !v);
    const go = async (pin) => { WD = await api("/watchdog", { method: "PUT", body: { ...WDRAFT, pin } }); WDRAFT = null; DIRTY = null; await loadAudit(); render(); toast({ app: "sys", title: "บันทึกค่า watchdog แล้ว", body: "" }); };
    if (reducing) pinModal("บันทึกค่า watchdog", "ปิด watchdog หรือเลิกดูแลอุปกรณ์บางกลุ่ม ถือเป็นการลดการป้องกัน ต้องใส่ PIN", go); else go(null).catch(showErr);
  };
  root.querySelectorAll("[data-wdrestart]").forEach((b) => (b.onclick = () => { const comp = b.dataset.wdrestart;
    pinModal(`รีสตาร์ท ${wdLabel(comp)}`, "ระหว่างรีสตาร์ทอุปกรณ์นี้จะไม่เฝ้าระวังชั่วคราว ยืนยันด้วย PIN", async (pin) => {
      const r = await api("/watchdog/restart", { method: "POST", body: { component: comp, pin } }); await Promise.all([loadWatchdog(), loadAudit()]); render();
      toast({ app: "sys", title: `ขอรีสตาร์ท ${wdLabel(comp)} แล้ว`, body: WD_STATUS[r.status]?.[1] === "จำลอง" ? "โหมดสาธิต: บันทึกคำขอแต่ไม่ได้สั่งอุปกรณ์จริง" : "ยังไม่มีตัวรับคำสั่ง ระบบบันทึกคำขอไว้" }); }); }));
  root.querySelectorAll("[data-agroup]").forEach((b) => (b.onclick = async () => { AGROUP = b.dataset.agroup; await loadAudit().catch(showErr); render(); }));
  const more = root.querySelector("[data-amore]"); if (more) more.onclick = async () => { more.disabled = true; await loadAudit(true).catch(showErr); render(); };
}

function bindConfig(root) {
  bindCameras(root); bindZones(root); bindCamSettings(root); bindDetection(root); bindSchedule(root); bindUsers(root); bindSystem(root); bindSettingsMore(root);
}

/* ---------- เตือนก่อนออกจากหน้าเมื่อยังไม่บันทึก ---------- */
let LAST_HASH = location.hash, SKIP_HASH = false;
addEventListener("hashchange", (e) => {
  if (SKIP_HASH) { SKIP_HASH = false; e.stopImmediatePropagation(); return; }
  if (DIRTY && !confirm(`${DIRTY} ออกจากหน้านี้และทิ้งการแก้?`)) { e.stopImmediatePropagation(); SKIP_HASH = true; location.hash = LAST_HASH; return; }
  if (DIRTY) { DIRTY = null; ZED = null; SDRAFT = null; CDRAFT = null; WDRAFT = null; ESPDRAFT = null; RDRAFT = null; NDRAFT = null; SYSDRAFT = null; }
  if (!location.hash.startsWith("#/settings/zones")) ZED = null;
  if (!location.hash.startsWith("#/settings/schedule")) SDRAFT = null;
  if (!location.hash.startsWith("#/settings/cameras")) { CDRAFT = null; SAMPLES = null; }
  LAST_HASH = location.hash;
});
addEventListener("beforeunload", (e) => { if (DIRTY) { e.preventDefault(); e.returnValue = ""; } });
