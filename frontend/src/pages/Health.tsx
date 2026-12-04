/* สุขภาพระบบ: ผังบ้าน 2.5D เป็นตัวเด่น (ป้ายสถานะบนภาพ) → คลิกอุปกรณ์ดูรายละเอียดใต้ภาพ · ปุ่ม "ดูทุกส่วน" เปิดตาราง heartbeat เต็ม */
import { useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";
import { api } from "../lib/api";
import { COMP } from "../lib/labels";
import { useData } from "../lib/useData";
import { useApp } from "../state";
import { Card, Loading, Note } from "../components/ui";
import { NetworkMap, TONE, type Dev, type Link, type St, type Wifi } from "../components/NetworkMap";

const ST_TH: Record<string, [string, string]> = { ok: ["ปกติ", "bg-acc-tint text-acc"], unknown: ["ยังไม่เคยรายงาน", "bg-grey-tint text-grey"], degraded: ["ช้ากว่าปกติ", "bg-amber-tint text-amber"], down: ["ขาดการติดต่อ", "bg-red-tint text-red"], idle: ["จำลอง", "bg-grey-tint text-grey"] };

export function Health() {
  const { S } = useApp();
  const [h, reload] = useData(() => api("/health"));
  const [sel, setSel] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  // heartbeat หายเงียบไม่มีเหตุการณ์สดมาเตือน จึงโหลดใหม่ทุก 10 วิ ให้ผังเปลี่ยนสีทันอุปกรณ์หลุด
  useEffect(() => { const t = setInterval(reload, 10_000); return () => clearInterval(t); }, [reload]);
  if (!h) return <Loading />;
  const by = (n: string) => h.components.find((c: any) => c.component === n) || {};
  const stale = (c: any, max: number) => (c.status === "ok" && c.age_s != null && c.age_s > max ? "down" : c.status || "unknown");
  const met = (c: any) => { const m = c.metrics || {}; return [m.fps && `${m.fps} FPS`, m.latency_ms && `ตอบ ${(m.latency_ms / 1000).toFixed(1)} วินาที`, m.rssi && `สัญญาณ ${m.rssi} dBm`, m.used_pct && `ใช้ ${m.used_pct}%`, m.resolution && `${m.resolution} · ${m.codec || ""}`, m.model].filter(Boolean).join(" · ") || "–"; };
  const chip = (s: string) => <span className={`chip ${ST_TH[s]?.[1]}`}>{ST_TH[s]?.[0] || s}</span>;
  const th = (s: string) => ST_TH[s]?.[0] || s;
  const ago = (c: any) => (c.age_s != null ? `ติดต่อล่าสุด ${c.age_s} วินาทีที่แล้ว` : "ยังไม่เคยรายงาน");
  const group = (t: string, rows: [string, number][], ok?: boolean) => (
    <Card title={t} action={ok != null ? <span className={ok ? "text-acc" : "text-red"}>{ok ? "ใช้ได้" : "ใช้ไม่ได้"}</span> : null}>
      <ul className="flex flex-col gap-2">{rows.map(([n, max]) => { const c = by(n); return (
        <li key={n} className="row-item flex-wrap"><b className="flex-1 min-w-[160px]">{COMP[n]}</b>{chip(stale(c, max))}
          <span className="w-full text-[13px] text-muted num">{met(c)} · {c.age_s != null ? `${c.age_s} วินาทีที่แล้ว` : "–"}</span></li>); })}</ul>
    </Card>
  );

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
    { id: "cloud", name: "อินเทอร์เน็ต", short: "อินเทอร์เน็ต", img: "health/cloud.webp", x: 1275, y: 66, st: lineS, chip: h.line_configured ? "ใช้ส่ง LINE" : "จำลองการส่ง",
      lines: ["ทางออกไปบริการ LINE", "ระบบยังไม่ได้วัดสถานะเน็ตโดยตรง"] },
    { id: "phone", name: "มือถือเจ้าของบ้าน (LINE)", short: "LINE", img: "health/phone.webp", x: 1440, y: 92, st: lineS, chip: h.line_configured ? "พร้อมส่ง" : "จำลองการส่ง",
      lines: [`โควตาเดือนนี้ ${h.line_quota.used}/${h.line_quota.limit}`, "รับแจ้งเตือนน่าสงสัยและผู้บุกรุก"] },
  ];
  // ทิศของเส้น = ทิศข้อมูล: ภาพ กล้อง→เราเตอร์→แม่ข่าย · แจ้งเตือน เราเตอร์→เน็ต→มือถือ · คำสั่ง ตู้→ไซเรน
  const links: Link[] = [
    { id: "cam", pts: [[672, 528], [735, 508], [735, 330], [640, 292], [640, 238]], st: camS, kind: "cable", brk: [735, 420] },
    { id: "srv", pts: [[612, 226], [548, 206]], st: serverS === "degraded" ? "ok" : serverS, kind: "cable", brk: [580, 216] },
    { id: "net", pts: [[640, 200], [640, 150], [900, 70], [1180, 182]], st: lineS, kind: "cable" },
    { id: "phone", pts: [[1372, 150], [1442, 178], [1500, 160]], st: lineS, kind: "cable" },
    { id: "pwr", pts: [[1085, 372], [1085, 420], [1150, 446], [1150, 465]], st: "ok", kind: "power", active: !!S.siren },
  ];
  const wifi: Wifi[] = [{ from: [650, 222], to: [1060, 300], st: espS }];
  const led = (on: boolean) => (on ? "#3ddc84" : "#ef4444");
  const overlay = (
    <svg viewBox="0 0 1672 941" className="absolute inset-0 size-full pointer-events-none" aria-hidden>
      {[led(espS !== "down"), led(espS === "ok"), led(espS === "ok")].map((c, i) => <circle key={i} cx={1102} cy={265 + i * 15} r={5.5} fill={c} />)}
      <circle cx={1102} cy={311} r={5.5} fill={S.siren ? "#ff3b30" : "#9aa3ad"} className={S.siren ? "blink" : ""} />
      {S.siren && <circle cx={1176} cy={478} r={46} fill="none" stroke="#ff3b30" strokeWidth={6} className="nm-siren-on" style={{ transformOrigin: "1176px 478px", transformBox: "view-box" }} />}
      {S.spotlight && <circle cx={662} cy={545} r={26} fill="#fff7d6" opacity={0.75} style={{ filter: "blur(6px)" }} />}
    </svg>
  );

  // ยังไม่ได้เลือก = แสดงอุปกรณ์ที่มีปัญหาตัวแรก (ไซเรนดังนับเป็นเรื่องต้องดู) · ไม่มีปัญหา = สรุปรวม
  const problem = devs.find((d) => d.st === "down" || d.st === "degraded");
  const cur = devs.find((d) => d.id === sel) || problem;
  const allOk = h.vision_ok && h.siren_box_ok;

  return (
    <>
      <NetworkMap devs={devs} links={links} wifi={wifi} overlay={overlay} sel={cur?.id ?? null} onSel={setSel}>
        <div className="absolute left-3 top-3 sm:left-5 sm:top-5 max-w-[60%] rounded-2xl bg-white/85 text-[#121417] backdrop-blur px-3 py-2 sm:px-4 sm:py-3 shadow-sm pointer-events-none">
          <b className="flex items-center gap-2 text-[15px] sm:text-lg"><span className="size-2.5 rounded-full" style={{ background: allOk ? TONE.ok : TONE.down }} />{allOk ? "ระบบทำงานครบทุกส่วน" : "มีบางส่วนต้องตรวจ"}</b>
          <span className="hidden sm:inline text-[13px] text-[#4b5563]">คลิกป้ายบนอุปกรณ์เพื่อดูรายละเอียดด้านล่าง</span>
        </div>
      </NetworkMap>

      <section className="card p-5" aria-live="polite" aria-label="รายละเอียดอุปกรณ์">
        {cur ? (
          <div className="flex flex-col sm:flex-row gap-5 sm:items-center">
            <img src={cur.img} alt="" className={`size-28 object-contain shrink-0 self-center ${cur.st === "down" && cur.id !== "siren" ? "grayscale opacity-60" : ""}`} />
            <div className="flex-1 min-w-0 flex flex-col gap-1.5">
              <div className="flex items-center gap-2 flex-wrap"><b className="text-lg">{cur.name}</b>
                <span className="chip text-white" style={{ background: TONE[cur.st] }}>{cur.chip}</span>
                {!sel && problem && <span className="text-[12px] text-muted">แสดงอุปกรณ์ที่มีปัญหาให้อัตโนมัติ</span>}</div>
              {cur.lines.map((t, i) => <span key={i} className="text-sm text-muted num">{t}</span>)}
            </div>
            {sel && <button type="button" className="btn self-start" onClick={() => setSel(null)}>ปิด</button>}
          </div>
        ) : (
          <div className="flex flex-col gap-3">
            <b className="text-lg">ทุกอุปกรณ์ทำงานปกติ</b>
            <div className="flex flex-wrap gap-2">{devs.map((d) => (
              <button key={d.id} type="button" className="row-item !py-2 !px-3 flex items-center gap-2" onClick={() => setSel(d.id)}>
                <img src={d.img} alt="" className="size-8 object-contain" /><span className="text-sm font-medium">{d.short}</span>
                <span className="size-2 rounded-full" style={{ background: TONE[d.st] }} /></button>))}</div>
          </div>
        )}
      </section>

      <button type="button" className="btn self-start flex items-center gap-2" aria-expanded={all} onClick={() => setAll(!all)}>
        <ChevronDown size={16} className={`transition-transform ${all ? "rotate-180" : ""}`} />{all ? "ซ่อนรายละเอียดทุกส่วน" : "ดูทุกส่วน"}</button>
      {all && (
        <div className="grid gap-4 lg:grid-cols-2">
          {group("ทางภาพ", [["cam:front", 30], ["pipeline", 30], ["vlm", 60]], h.vision_ok)}
          {group("ตู้ควบคุมไซเรน", [["esp32", 15]], h.siren_box_ok)}
          {group("เครื่องแม่ข่าย", [["disk", 120], ["db", 120]])}
          <Card title="การแจ้งเตือน LINE"><div className="row-item flex-wrap"><b className="flex-1">LINE Messaging API</b>
            <span className={`chip ${h.line_configured ? "bg-acc-tint text-acc" : "bg-grey-tint text-grey"}`}>{h.line_configured ? "พร้อมส่ง" : "จำลองการส่ง"}</span>
            <span className="w-full text-[13px] text-muted num">โควตาเดือนนี้ {h.line_quota.used}/{h.line_quota.limit}</span></div></Card>
        </div>
      )}
      {S.demo && <Note>โหมดสาธิต: heartbeat มาจากอุปกรณ์จำลองในเครื่องแม่ข่าย ระบบจริงอุปกรณ์จะส่งมาเอง</Note>}
    </>
  );
}
