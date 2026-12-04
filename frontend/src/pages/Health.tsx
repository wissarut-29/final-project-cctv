/* สุขภาพระบบ: ผังบ้านมีเส้นเคลื่อนไหว + แผ่นสถานะ 4 ช่อง + ตารางส่วนประกอบจาก heartbeat */
import { useEffect } from "react";
import { api } from "../lib/api";
import { COMP } from "../lib/labels";
import { useData } from "../lib/useData";
import { useApp } from "../state";
import { Card, Loading, Note } from "../components/ui";
import { NetworkMap, type Dev, type Link, type St } from "../components/NetworkMap";

const ST_TH: Record<string, [string, string]> = { ok: ["ปกติ", "bg-acc-tint text-acc"], unknown: ["ยังไม่เคยรายงาน", "bg-grey-tint text-grey"], degraded: ["ช้ากว่าปกติ", "bg-amber-tint text-amber"], down: ["ขาดการติดต่อ", "bg-red-tint text-red"] };

export function Health() {
  const { S } = useApp();
  const [h, reload] = useData(() => api("/health"));
  // heartbeat หายเงียบไม่มีเหตุการณ์สดมาเตือน จึงโหลดใหม่ทุก 10 วิ ให้ผังเปลี่ยนสีทันอุปกรณ์หลุด
  useEffect(() => { const t = setInterval(reload, 10_000); return () => clearInterval(t); }, [reload]);
  if (!h) return <Loading />;
  const by = (n: string) => h.components.find((c: any) => c.component === n) || {};
  const stale = (c: any, max: number) => (c.status === "ok" && c.age_s != null && c.age_s > max ? "down" : c.status || "unknown");
  const met = (c: any) => { const m = c.metrics || {}; return [m.fps && `${m.fps} FPS`, m.latency_ms && `ตอบ ${(m.latency_ms / 1000).toFixed(1)} วินาที`, m.rssi && `สัญญาณ ${m.rssi} dBm`, m.used_pct && `ใช้ ${m.used_pct}%`, m.resolution && `${m.resolution} · ${m.codec || ""}`, m.model].filter(Boolean).join(" · ") || "–"; };
  const chip = (s: string) => <span className={`chip ${ST_TH[s]?.[1]}`}>{ST_TH[s]?.[0] || s}</span>;
  const cam = by("cam:front"), camS = stale(cam, 30), espS = stale(by("esp32"), 15);
  const ai = stale(by("pipeline"), 30) === "ok" && stale(by("vlm"), 60) === "ok" ? "ok" : stale(by("pipeline"), 30) === "ok" ? "degraded" : stale(by("pipeline"), 30);
  const group = (t: string, rows: [string, number][], ok?: boolean) => (
    <Card title={t} action={ok != null ? <span className={ok ? "text-acc" : "text-red"}>{ok ? "ใช้ได้" : "ใช้ไม่ได้"}</span> : null}>
      <ul className="flex flex-col gap-2">{rows.map(([n, max]) => { const c = by(n); return (
        <li key={n} className="row-item flex-wrap"><b className="flex-1 min-w-[160px]">{COMP[n]}</b>{chip(stale(c, max))}
          <span className="w-full text-[13px] text-muted num">{met(c)} · {c.age_s != null ? `${c.age_s} วินาทีที่แล้ว` : "–"}</span></li>); })}</ul>
    </Card>
  );
  const serverS = [stale(by("db"), 120), stale(by("disk"), 120)].includes("down") ? "down" : "ok";
  const routerS: St = camS === "ok" || espS === "ok" ? "ok" : camS === "down" && espS === "down" ? "down" : "unknown";
  const lineS: St = h.line_configured ? "ok" : "idle";
  const ago = (c: any) => (c.age_s != null ? `ติดต่อล่าสุด ${c.age_s} วินาทีที่แล้ว` : "ยังไม่เคยรายงาน");
  const th = (s: string) => ST_TH[s]?.[0] || s;
  const devs: Dev[] = [
    { id: "cam", name: "กล้องหน้าบ้าน", img: "health/camera.webp", x: 668, y: 540, st: camS as St, chip: th(camS), lines: [met(cam), ago(cam), `ไฟ LED กล้อง ${S.spotlight ? "เปิด" : "ปิด"}`, "ส่งภาพผ่านสาย LAN เข้าเราเตอร์"] },
    { id: "router", name: "เราเตอร์ Wi-Fi", img: "health/router.webp", x: 632, y: 228, st: routerS, chip: routerS === "ok" ? "ปกติ" : routerS === "down" ? "ขาดการติดต่อ" : "ไม่ทราบ", lines: ["ไม่มีตัววัดโดยตรง ดูจากกล้องและตู้ที่ต่อผ่าน", "กล้อง: สาย LAN · ตู้ควบคุม: Wi-Fi"] },
    { id: "server", name: "เครื่องแม่ข่าย (PC + GPU)", img: "health/server.webp", x: 505, y: 205, st: serverS as St, chip: th(serverS), lines: [`ตัวตรวจจับ: ${th(stale(by("pipeline"), 30))} · ${met(by("pipeline"))}`, `VLM: ${th(stale(by("vlm"), 60))} · ${met(by("vlm"))}`, `ดิสก์: ${met(by("disk"))}`, "go2rtc · YOLO · VLM · FastAPI · ฐานข้อมูล"] },
    { id: "box", name: "ตู้ควบคุม ESP32", img: "health/controlbox.webp", x: 1068, y: 330, st: espS as St, chip: th(espS), lines: [met(by("esp32")), ago(by("esp32")), "รับคำสั่งทาง Wi-Fi (MQTT)", "ไฟบนฝา: ไฟเลี้ยง · Wi-Fi · MQTT · ไซเรน"] },
    { id: "siren", name: "ไซเรน 12V", img: "health/siren.webp", x: 1176, y: 478, st: S.siren ? "down" : espS === "ok" ? "ok" : "unknown", chip: S.siren ? "กำลังดัง" : espS === "ok" ? "พร้อม" : "ไม่ทราบ", lines: [S.siren ? "ไซเรนกำลังทำงาน" : "เงียบ รอคำสั่ง", "ต่อสายไฟจากรีเลย์ในตู้ควบคุม", h.siren_box_ok ? "" : "ตู้ขาดการติดต่อ: ใช้ไซเรนกล้องสำรอง"].filter(Boolean) },
    { id: "cloud", name: "อินเทอร์เน็ต", img: "health/cloud.webp", x: 1280, y: 110, st: lineS, chip: h.line_configured ? "ใช้ส่ง LINE" : "จำลองการส่ง", lines: ["ทางออกไปบริการ LINE", "ระบบยังไม่ได้วัดสถานะเน็ตโดยตรง"] },
    { id: "phone", name: "มือถือเจ้าของบ้าน (LINE)", img: "health/phone.webp", x: 1520, y: 165, st: lineS, chip: h.line_configured ? "พร้อมส่ง" : "จำลองการส่ง", lines: [`โควตาเดือนนี้ ${h.line_quota.used}/${h.line_quota.limit}`, "รับแจ้งเตือนน่าสงสัยและผู้บุกรุก"] },
  ];
  const links: Link[] = [
    { d: "M 700 528 C 800 480 800 330 700 290 S 650 245 640 236", st: camS as St, kind: "cable" },
    { d: "M 600 228 L 548 220", st: serverS as St, kind: "cable" },
    { d: "M 660 212 C 820 150 960 190 1045 262", st: espS as St, kind: "wifi" },
    { d: "M 1085 372 C 1090 412 1120 440 1142 456", st: "ok", kind: "power", active: !!S.siren },
    { d: "M 640 185 C 720 40 1020 30 1180 118", st: lineS, kind: "cable" },
    { d: "M 1385 125 C 1420 110 1440 150 1458 178", st: lineS, kind: "cable" },
  ];
  const led = (on: boolean, bad = "#d92d20") => (on ? "#3ddc84" : bad);
  const overlay = (
    <svg viewBox="0 0 1672 941" className="absolute inset-0 size-full pointer-events-none" aria-hidden>
      {[led(espS !== "down"), led(espS === "ok"), led(espS === "ok")].map((c, i) => <circle key={i} cx={1102} cy={265 + i * 15} r={5.5} fill={c} />)}
      <circle cx={1102} cy={311} r={5.5} fill={S.siren ? "#ff3b30" : "#9aa3ad"} className={S.siren ? "blink" : ""} />
      {S.siren && <circle cx={1176} cy={478} r={46} fill="none" stroke="#ff3b30" strokeWidth={6} className="nm-siren-on" style={{ transformOrigin: "1176px 478px", transformBox: "view-box" }} />}
      {S.spotlight && <circle cx={662} cy={545} r={26} fill="#fff7d6" opacity={0.75} style={{ filter: "blur(6px)" }} />}
    </svg>
  );
  return (
    <>
      <NetworkMap devs={devs} links={links} overlay={overlay}>
        <div className="absolute left-3 top-3 sm:left-5 sm:top-5 max-w-[60%] rounded-2xl bg-canvas/85 backdrop-blur px-3 py-2 sm:px-4 sm:py-3 shadow-sm pointer-events-none">
          <b className="block text-[15px] sm:text-lg">{h.vision_ok && h.siren_box_ok ? "ระบบทำงานครบทุกส่วน" : "มีบางส่วนต้องตรวจ"}</b>
          <span className="hidden sm:inline text-[13px] text-muted">{h.vision_ok ? "ทางภาพใช้ได้" : "ทางภาพใช้ไม่ได้"} · {h.siren_box_ok ? "ไซเรนภายนอกพร้อม" : "ตู้ควบคุมขาดการติดต่อ"}</span>
          <span className="hidden sm:block text-[12px] text-muted mt-1">ชี้หรือแตะจุดบนอุปกรณ์เพื่อดูรายละเอียด</span>
        </div>
      </NetworkMap>
      <div className="grid gap-4 grid-cols-2 lg:grid-cols-4">
        <div className="card p-5 flex flex-col items-center text-center"><img src="health/camera.webp" alt="" className={`size-[92px] object-contain ${camS === "ok" ? "" : "grayscale opacity-60"}`} /><b className="mt-2">กล้องหน้าบ้าน</b>{chip(camS)}<span className="text-[12px] text-muted mt-1">{cam.age_s != null ? `ล่าสุด ${cam.age_s} วินาทีที่แล้ว` : "รอสัญญาณ"}</span></div>
        <div className="card p-5 flex flex-col items-center text-center"><img src="health/server.webp" alt="" className={`size-[92px] object-contain ${ai === "down" ? "grayscale opacity-60" : ""}`} /><b className="mt-2">ตัวตรวจจับ + VLM</b>{chip(ai)}<span className="text-[12px] text-muted mt-1">YOLO + Qwen3-VL</span></div>
        <div className="card p-5 flex flex-col items-center text-center"><img src="health/controlbox.webp" alt="" className={`size-[92px] object-contain ${espS === "ok" ? "" : "grayscale opacity-60"}`} /><b className="mt-2">ตู้ควบคุมไซเรน</b>{chip(espS)}<span className="text-[12px] text-muted mt-1">{h.siren_box_ok ? "ไซเรนภายนอกพร้อม" : "ใช้ไซเรนกล้องสำรอง"}</span></div>
        <div className="card p-5 flex flex-col items-center text-center"><img src="health/phone.webp" alt="" className="size-[92px] object-contain" /><b className="mt-2">การแจ้งเตือน LINE</b>
          <span className={`chip ${h.line_configured ? "bg-acc-tint text-acc" : "bg-grey-tint text-grey"}`}>{h.line_configured ? "พร้อมส่ง" : "จำลองการส่ง"}</span><span className="text-[12px] text-muted mt-1">โควตา {h.line_quota.used}/{h.line_quota.limit}</span></div>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        {group("ทางภาพ", [["cam:front", 30], ["pipeline", 30], ["vlm", 60]], h.vision_ok)}
        {group("ตู้ควบคุมไซเรน", [["esp32", 15]], h.siren_box_ok)}
        {group("เครื่องแม่ข่าย", [["disk", 120], ["db", 120]])}
      </div>
      {S.demo && <Note>โหมดสาธิต: heartbeat มาจากอุปกรณ์จำลองในเครื่องแม่ข่าย ระบบจริงอุปกรณ์จะส่งมาเอง</Note>}
    </>
  );
}
