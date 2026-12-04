/* สุขภาพระบบ: ผังบ้าน 2.5D เป็นตัวเด่น · heartbeat สดเต้นบนผัง (คลื่นเรดาร์ + หัวใจวิ่งไปแม่ข่าย)
   ใต้ภาพ: รายละเอียดอุปกรณ์ที่เลือก + จอคลื่นหัวใจทุกส่วน · ปุ่ม "ดูทุกส่วน" เปิดตารางเต็ม
   สถานะทั้งหมดมาจาก useHealth() ชุดเดียวกับแดชบอร์ด ไม่คำนวณซ้ำ */
import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { COMP } from "../lib/labels";
import { useHealth } from "../lib/health";
import { useApp } from "../state";
import { Card, Loading, Note } from "../components/ui";
import { NetworkMap, TONE, type Beat, type Link, type St, type Wifi } from "../components/NetworkMap";
import { Ecg } from "../components/Ecg";
import { ST_TH } from "../lib/devices";

/* ส่วนประกอบที่ส่ง heartbeat → อุปกรณ์บนผัง + เส้นทางที่สัญญาณวิ่งไปเครื่องแม่ข่าย */
const TO_SERVER: [number, number][] = [[612, 226], [548, 206]];
const HB_DEV: Record<string, { dev: string; route?: [number, number][] }> = {
  "cam:front": { dev: "cam", route: [[672, 528], [735, 508], [735, 330], [640, 292], [640, 238], ...TO_SERVER] },
  esp32: { dev: "box", route: [[1060, 300], [650, 222], ...TO_SERVER] },
  pipeline: { dev: "server" }, vlm: { dev: "server" }, disk: { dev: "server" }, db: { dev: "server" },
};
const MAX_AGE: Record<string, number> = { "cam:front": 30, pipeline: 30, vlm: 60, esp32: 15, disk: 120, db: 120 };


export function Health() {
  const { S } = useApp();
  const { health: h, dev, beats } = useHealth();
  const [sel, setSel] = useState<string | null>(() => { const v = sessionStorage.getItem("health.sel"); sessionStorage.removeItem("health.sel"); return v; });
  const [all, setAll] = useState(false);
  if (!h || !dev) return <Loading />;
  const { devs, by, stale, met, camS, espS, serverS, lineS } = dev;
  const chip = (s: string) => <span className={`chip ${ST_TH[s]?.[1]}`}>{ST_TH[s]?.[0] || s}</span>;
  const group = (t: string, rows: [string, number][], ok?: boolean) => (
    <Card title={t} action={ok != null ? <span className={ok ? "text-acc" : "text-red"}>{ok ? "ใช้ได้" : "ใช้ไม่ได้"}</span> : null}>
      <ul className="flex flex-col gap-2">{rows.map(([n, max]) => { const c = by(n); return (
        <li key={n} className="row-item flex-wrap"><b className="flex-1 min-w-[160px]">{COMP[n]}</b>{chip(stale(c, max))}
          <span className="w-full text-[13px] text-muted num">{met(c)} · {c.age_s != null ? `${c.age_s} วินาทีที่แล้ว` : "–"}</span></li>); })}</ul>
    </Card>
  );

  // ทิศของเส้น = ทิศข้อมูล: ภาพ กล้อง→เราเตอร์→แม่ข่าย · แจ้งเตือน เราเตอร์→เน็ต→มือถือ · คำสั่ง ตู้→ไซเรน
  const links: Link[] = [
    { id: "cam", pts: [[672, 528], [735, 508], [735, 330], [640, 292], [640, 238]], st: camS, kind: "cable", brk: [735, 420] },
    { id: "srv", pts: [[612, 226], [548, 206]], st: serverS === "degraded" ? "ok" : serverS, kind: "cable", brk: [580, 216] },
    { id: "net", pts: [[640, 200], [640, 150], [900, 70], [1180, 182]], st: lineS, kind: "cable" },
    { id: "phone", pts: [[1372, 150], [1442, 178], [1500, 160]], st: lineS, kind: "cable" },
    { id: "pwr", pts: [[1085, 372], [1085, 420], [1150, 446], [1150, 465]], st: "ok", kind: "power", active: !!S.siren },
  ];
  const wifi: Wifi[] = [{ from: [650, 222], to: [1060, 300], st: espS }];
  const pos = Object.fromEntries(devs.map((d) => [d.id, d]));
  const mapBeats: Beat[] = Object.entries(HB_DEV).map(([comp, m]) => {
    const at = (beats[comp] || []).at(-1) || 0, d = pos[m.dev];
    return { id: comp, at, x: d.x, y: d.y + (d.below ? -40 : 40), route: m.route };
  });
  // ป้ายเต้นตามจังหวะล่าสุดของอุปกรณ์นั้น (แม่ข่ายรวมหลายส่วน)
  const pulse = Object.fromEntries(devs.map((d) => [d.id, Math.max(0, ...Object.entries(HB_DEV).filter(([, m]) => m.dev === d.id).map(([c]) => (beats[c] || []).at(-1) || 0))]));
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
      <NetworkMap devs={devs} links={links} wifi={wifi} beats={mapBeats.filter((b) => b.route || b.id === "pipeline")} pulse={pulse} overlay={overlay} sel={cur?.id ?? null} onSel={setSel}>
        <div className="nm-summary absolute left-[2%] bottom-[3%] max-w-[46%] rounded-2xl bg-white/88 text-[#121417] backdrop-blur px-[1.1em] py-[.7em] shadow-sm pointer-events-none">
          <b className="flex items-center gap-2 text-[1.2em]"><span className="size-2.5 rounded-full" style={{ background: allOk ? TONE.ok : TONE.down }} />{allOk ? "ระบบทำงานครบทุกส่วน" : "มีบางส่วนต้องตรวจ"}</b>
          <span className="text-[.9em] text-[#4b5563]">คลิกป้ายบนอุปกรณ์เพื่อดูรายละเอียดด้านล่าง</span>
        </div>
      </NetworkMap>

      {cur && (
        <section className="card p-5" aria-live="polite" aria-label="รายละเอียดอุปกรณ์">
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
        </section>
      )}

      {/* จอคลื่นหัวใจ: 1 ยอด = heartbeat 1 ครั้งที่มาถึงจริง · เงียบเกินกำหนด = เส้นแบนแดง */}
      <section className="card p-5" aria-label="สัญญาณชีพของระบบ">
        <div className="flex items-center justify-between gap-2 mb-3"><b className="text-[17px]">สัญญาณชีพของระบบ</b>
          <span className="text-[12px] text-muted">ยอดคลื่น = heartbeat ที่อุปกรณ์ส่งมา · ย้อนหลัง 60 วินาที</span></div>
        <ul className="flex flex-col gap-1">{Object.keys(HB_DEV).map((comp) => {
          const c = by(comp), st = stale(c, MAX_AGE[comp]) as St, mine = cur && HB_DEV[comp].dev === cur.id;
          return (
            <li key={comp} className={`grid grid-cols-[minmax(0,9.5rem)_1fr_auto] items-center gap-3 rounded-2xl px-3 py-1 ${mine ? "bg-card2 ring-1 ring-line" : ""}`} style={{ color: TONE[st] }}>
              <button type="button" className="text-left text-sm font-medium text-ink truncate hover:underline" onClick={() => setSel(HB_DEV[comp].dev)}>{COMP[comp]}</button>
              <Ecg beats={beats[comp] || []} st={st} id={comp.replace(":", "-")} />
              <span className="text-[12px] num text-right w-24 shrink-0" style={{ color: st === "ok" ? "var(--muted)" : TONE[st] }}>
                {st === "down" ? `ขาดสัญญาณ${c.age_s != null ? ` ${c.age_s} วิ` : ""}` : c.age_s != null ? `${c.age_s} วิที่แล้ว` : "รอสัญญาณ"}</span>
            </li>); })}</ul>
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
