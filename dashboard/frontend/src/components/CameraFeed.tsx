/* ภาพกล้อง 16:9: แหล่งภาพ sample / url (ภาพ, วิดีโอ, HLS) / go2rtc / ภาพจำลอง
   ทับด้วย: บังความเป็นส่วนตัว, กรอบตรวจจับจริงจาก backend, ป้ายลอยแบบกระจก (ตามภาพอ้างอิง) */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { BOXC } from "../lib/labels";
import { fD, fT, nowMs } from "../lib/time";
import { useApp } from "../state";
import { API } from "../lib/api";

const IMG_RE = /\.(jpe?g|png|webp|gif)(\?|#|$)/i, VID_RE = /\.(mp4|webm|mov|m4v|ogv|ogg)(\?|#|$)/i, HLS_RE = /\.m3u8(\?|#|$)/i;
export const urlKind = (u: string) => (HLS_RE.test(u) ? "hls" : VID_RE.test(u) ? "video" : IMG_RE.test(u) ? "image" : "unknown");
export const P2 = ([x, y]: number[]) => `${(x * 1600).toFixed(1)},${(y * 900).toFixed(1)}`;

function Hls({ src, onErr }: { src: string; onErr: () => void }) {
  const v = useRef<HTMLVideoElement>(null);
  const errRef = useRef(onErr); errRef.current = onErr;   // onErr เปลี่ยนทุกครั้งที่หน้าจอวาดใหม่ ไม่ให้ตัวเล่นถูกสร้างใหม่ตาม
  useEffect(() => {
    const onErr = () => errRef.current();
    const el = v.current!; let h: any = null; let dead = false;
    // hls.js ก่อน: Chrome รุ่นใหม่ตอบว่าเล่น HLS เองได้ แต่อ่าน TS ของ go2rtc ไม่ได้ (DEMUXER_ERROR_COULD_NOT_PARSE ทดสอบ 11 ธ.ค.)
    // ตัวเล่นของเบราว์เซอร์ใช้เฉพาะเมื่อไม่มี MSE (iPhone รุ่นเก่า)
    const native = () => { el.onerror = onErr; el.src = src; el.play().catch(() => {}); };
    import("hls.js").then(({ default: H }) => {
      if (dead) return;
      if (!H.isSupported()) return el.canPlayType("application/vnd.apple.mpegurl") ? native() : onErr();
      // ปิด worker: CSP ไม่อนุญาต worker จาก blob
      h = new H({ enableWorker: false, lowLatencyMode: true, backBufferLength: 10, manifestLoadingMaxRetry: 2 });
      h.on(H.Events.ERROR, (_: unknown, d: any) => d.fatal && onErr()); h.loadSource(src); h.attachMedia(el);
    });
    return () => { dead = true; h?.destroy(); el.onerror = null; };
  }, [src]);
  return <video ref={v} className="layer" autoPlay muted playsInline />;  // ไม่ใส่ loop: ภาพสดวนซ้ำแล้วเวลากระโดดถอยหลัง
}

/* ภาพสด go2rtc: ดึง fMP4 ต่อเนื่อง (stream.mp4) แล้วป้อนเข้า MediaSource เอง
   - Chrome ไม่เล่น <video src=stream.mp4> ที่ไม่มีจุดจบ (ค้างที่ 0) · HLS ของ go2rtc ท่อนละ 0.5 วิ ผ่าน Funnel แล้วกระตุกย้อน (ทดสอบ 11 ธ.ค.)
   - ไม่มี MediaSource (iPhone) → HLS ของเบราว์เซอร์ · ภาพค้างในบัฟเฟอร์เกิน 1.5 วิ → กระโดดไปท้าย ให้ภาพสดจริงเสมอ */
const avc1 = (b: Uint8Array) => {   // อ่าน profile/level จากกล่อง avcC ใน init segment → codecs ของ MSE
  for (let i = 0; i + 8 < b.length; i++) if (b[i] === 0x61 && b[i + 1] === 0x76 && b[i + 2] === 0x63 && b[i + 3] === 0x43)
    return "avc1." + [b[i + 5], b[i + 6], b[i + 7]].map((x) => x.toString(16).padStart(2, "0")).join("");
  return null;
};

function Go2rtcLive({ src, onErr }: { src: string; onErr: () => void }) {
  const url = `${API}/go2rtc/stream.%s?src=${encodeURIComponent(src)}`;
  const [hls, setHls] = useState(!("MediaSource" in window));
  const v = useRef<HTMLVideoElement>(null);
  const errRef = useRef(onErr); errRef.current = onErr;
  useEffect(() => {
    if (hls) return;
    const el = v.current!, ms = new MediaSource(), ac = new AbortController();
    let sb: SourceBuffer | null = null, head = new Uint8Array(0), dead = false;
    const queue: Uint8Array[] = [];
    const pump = () => {
      if (!sb || sb.updating || dead) return;
      const b = sb.buffered;
      if (b.length && el.currentTime - b.start(0) > 20) { sb.remove(b.start(0), el.currentTime - 5); return; }   // ไม่ให้บัฟเฟอร์โตเรื่อยๆ
      const c = queue.shift(); if (c) sb.appendBuffer(c as BufferSource);
    };
    const live = setInterval(() => { const b = el.buffered; if (b.length && b.end(b.length - 1) - el.currentTime > 1.5) el.currentTime = b.end(b.length - 1) - 0.2; if (el.paused) el.play().catch(() => {}); }, 1000);
    el.src = URL.createObjectURL(ms);
    ms.addEventListener("sourceopen", async () => {
      try {
        const r = await fetch(url.replace("%s", "mp4"), { signal: ac.signal, credentials: "same-origin" });
        if (!r.ok || !r.body) throw new Error(String(r.status));
        const rd = r.body.getReader();
        for (;;) {
          const { value, done } = await rd.read(); if (done || dead) break;
          if (!sb) {
            const m = new Uint8Array(head.length + value.length); m.set(head); m.set(value, head.length); head = m;
            const codec = avc1(head); if (!codec) { if (head.length > 512 * 1024) throw new Error("no avcC"); continue; }
            sb = ms.addSourceBuffer(`video/mp4; codecs="${codec}"`); sb.mode = "segments"; sb.addEventListener("updateend", pump);
            queue.push(head); head = new Uint8Array(0);
          } else queue.push(value);
          pump();
        }
      } catch (e) { if (!dead) setHls(true); }
    }, { once: true });
    return () => { dead = true; clearInterval(live); ac.abort(); URL.revokeObjectURL(el.src); el.removeAttribute("src"); el.load(); };
  }, [hls, url]);
  if (hls) return <Hls src={url.replace("%s", "m3u8")} onErr={() => errRef.current()} />;
  return <video ref={v} className="layer" autoPlay muted playsInline />;
}

function RefreshImg({ src, every, onErr, onOk }: { src: string; every: number; onErr: () => void; onOk: () => void }) {
  const [t, setT] = useState(0);
  useEffect(() => { if (!every) return; const i = setInterval(() => setT(Date.now()), every * 1000); return () => clearInterval(i); }, [every]);
  const u = every && t ? `${src}${src.includes("?") ? "&" : "?"}_t=${t}` : src;
  return <img className="layer" src={u} alt="" onError={onErr} onLoad={onOk} />;
}

/* ภาพจำลอง: กรอบ "คนเดินผ่าน" ขยับเอง ให้เห็นว่าภาพยังสด */
function Sim({ k }: { k: string }) {
  const c = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    let raf = 0; const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches; let last = -1e9;
    const loop = (t: number) => {
      raf = requestAnimationFrame(loop);
      if (reduced && t - last < 1000) return; last = t;
      const cv = c.current; if (!cv) return; const r = cv.getBoundingClientRect(); if (!r.width) return;
      const dpr = Math.min(2, devicePixelRatio || 1), W = Math.round(r.width * dpr), H = Math.round(r.height * dpr);
      if (cv.width !== W) { cv.width = W; cv.height = H; }
      const g = cv.getContext("2d")!; g.clearRect(0, 0, W, H);
      const u = ((t + k.length * 3000) / 14000) % 1, x = (-0.08 + u * 1.16) * W, y = 0.36 * H, w = 0.045 * W, h = 0.22 * H;
      g.strokeStyle = "rgba(220,225,230,.9)"; g.lineWidth = 2 * dpr; g.strokeRect(x, y, w, h);
    };
    raf = requestAnimationFrame(loop); return () => cancelAnimationFrame(raf);
  }, [k]);
  return <canvas ref={c} className="layer" />;
}

function Scene() {
  return (
    <svg className="layer" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice" aria-hidden>
      <rect width="1600" height="900" fill="#1D2530" /><rect width="1600" height="380" fill="#27303C" />
      <polygon points="0,900 1600,900 1600,560 0,620" fill="#1F2732" /><polygon points="0,620 1600,560 1600,540 0,600" fill="#323C49" />
      <rect x="980" y="150" width="520" height="420" fill="#2C3643" /><rect x="1130" y="300" width="130" height="250" fill="#181E26" />
      {Array.from({ length: 22 }, (_, k) => <rect key={k} x={70 + k * 40} y={330 - k * 1.1} width="10" height={270 + k * 0.6} fill="#3A4554" />)}
      <rect x="60" y="320" width="900" height="12" fill="#44505F" /><rect x="60" y="560" width="900" height="10" fill="#44505F" />
    </svg>
  );
}

export type FeedOpts = { det?: boolean; zones?: "privacy" | "none"; still?: boolean; at?: string | null; box?: { bbox: number[]; level: string; confidence?: number } | null; pills?: ReactNode; rounded?: string };

export function CameraFeed({ cam, o = {} }: { cam: any; o?: FeedOpts }) {
  const { S } = useApp();
  const [err, setErr] = useState(false);
  useEffect(() => setErr(false), [cam?.source_type, cam?.source_ref]);
  if (!cam) return <div className={`cam grid place-items-center ${o.rounded ?? ""}`}><span className="text-white/80">ยังไม่ได้เลือกกล้อง</span></div>;
  const online = S?.cameras_online?.[cam.key] ?? true;
  const ref = (cam.source_ref || "").trim();
  const onErr = () => setErr(true);
  let media: ReactNode = null, hint = "";
  const live = cam.source_type === "go2rtc" && cam.id != null;   // ภาพสดจาก go2rtc แยกจากสถานะของตัวตรวจจับ (โมเดล)
  if (cam.source_type === "sample" && ref) { const u = `samples/${encodeURIComponent(ref)}`; media = IMG_RE.test(ref) ? <img className="layer" src={u} alt="" onError={onErr} /> : <video className="layer" src={u} autoPlay muted loop playsInline onError={onErr} />; }
  else if (cam.source_type === "url" && ref) {
    const k = urlKind(ref);
    media = k === "hls" ? <Hls src={ref} onErr={onErr} /> : k === "video" ? <video className="layer" src={ref} autoPlay muted loop playsInline onError={onErr} /> : <RefreshImg src={ref} every={cam.opts?.refresh_sec || 2} onErr={onErr} onOk={() => setErr(false)} />;
  }
  else if (cam.source_type === "url" || cam.source_type === "sample") hint = "ยังไม่ได้ใส่แหล่งภาพ · ตั้งค่าที่ ตั้งค่า → กล้อง";
  else if (cam.source_type === "go2rtc" && cam.id != null) media = <Go2rtcLive src={ref || cam.key} onErr={onErr} />;
  else if (cam.source_type === "go2rtc") hint = "บันทึกกล้องก่อน แล้วภาพสดจาก go2rtc จะแสดงที่นี่";
  else media = <Sim k={cam.key} />;
  const det = o.box ?? (o.det !== false && S?.last_detection?.source === `cam:${cam.key}` ? S.last_detection : null);
  const privacy = o.zones === "none" ? [] : (cam.zones || []).filter((z: any) => z.kind === "privacy_mask" && z.enabled !== false);
  const label = det ? `บุคคล ${det.confidence != null ? Number(det.confidence).toFixed(2) : ""}`.trim() : "";
  const col = det ? BOXC[det.level] || "#FF5A5A" : "";
  const overlay = (msg: string) => (
    <div className="absolute inset-0 z-10 grid place-items-center bg-[#0f141b]/85 p-4 text-center">
      <div className="flex flex-col items-center gap-2"><img src="assets/empty-camera-offline.webp" alt="" className="w-24 opacity-90" /><b>{msg}</b></div>
    </div>
  );
  return (
    <div className={`cam ${o.rounded ?? ""}`}>
      <Scene />{media}
      <svg className="layer" viewBox="0 0 1600 900" preserveAspectRatio="none" aria-hidden>
        {privacy.map((z: any, i: number) => <polygon key={i} points={z.points.map(P2).join(" ")} fill="#0B100E" />)}
        {det?.bbox && <g>
          <rect x={det.bbox[0] * 1600} y={det.bbox[1] * 900} width={(det.bbox[2] - det.bbox[0]) * 1600} height={(det.bbox[3] - det.bbox[1]) * 900} fill="none" stroke={col} strokeWidth="5" rx="6" />
          <rect x={det.bbox[0] * 1600} y={det.bbox[1] * 900 - 56} width={label.length * 24 + 28} height="50" rx="12" fill={col} />
          <text x={det.bbox[0] * 1600 + 14} y={det.bbox[1] * 900 - 20} fill="#120C0C" fontSize="34" fontWeight="600" fontFamily="IBM Plex Sans Thai">{label}</text>
        </g>}
      </svg>
      {hint && overlay(hint)}
      {err && overlay(live ? "go2rtc เปิดภาพกล้องไม่ได้ · ตรวจว่ากล้องออนไลน์" : "เปิดแหล่งภาพไม่ได้ ตรวจ URL หรือเครือข่าย")}
      {!online && cam.enabled && cam.id != null && !live && overlay(`${cam.name} ขาดการเชื่อมต่อ · กำลังลองใหม่`)}
      <div className="absolute left-3 top-3 z-20 flex flex-wrap gap-2">
        <span className="pill-glass">{o.still ? "ภาพนิ่ง" : <><i className="size-2 rounded-full bg-[#E5484D]" />สด</>}</span>
        {live && !online && cam.enabled && !err && <span className="pill-glass">ระบบตรวจจับยังไม่ได้รับภาพ</span>}
        {o.pills}
      </div>
      <span className="pill-glass absolute left-3 bottom-3 z-20 num">{o.at ? `ภาพ ณ ${fD(Date.parse(o.at))} ${fT(o.at)}` : o.still ? cam.name : `${fD(nowMs())} ${fT(new Date(nowMs()).toISOString())}`}</span>
    </div>
  );
}
