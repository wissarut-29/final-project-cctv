/* แดชบอร์ดตามภาพอ้างอิง smart home: ภาพกล้องใหญ่ + ป้ายลอย | รายการเหตุที่ต้องดู
   แถวการ์ดอุปกรณ์ (ไซเรน, ตู้ควบคุม, โหมด) | กราฟรายชั่วโมง + VLM | ตัวเลขวันนี้ · ข้อมูลทั้งหมดจากระบบจริง */
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis } from "recharts";
import { ChevronRight, DoorOpen, House, Lightbulb, Lock } from "lucide-react";
import { api } from "../lib/api";
import { useHealth } from "../lib/health";
import { TONE } from "../components/NetworkMap";
import { MODES, SRC, ST, title } from "../lib/labels";
import { daysToQuotaReset, fDay, fHM, hourNow, mmss, secsLeft } from "../lib/time";
import { useData } from "../lib/useData";
import { useApp } from "../state";
import { CameraFeed } from "../components/CameraFeed";
import { ControlBoxArt, SirenArt } from "../components/art";
import { Card, Empty, LevelChip, QuotaBar, Tile, Tiles } from "../components/ui";

async function loadDash() {
  const [o, l, d] = await Promise.all([api("/incidents?days=7&status=open"), api("/incidents?days=30&limit=5"), api("/stats/summary?days=1")]);
  const heat: number[] = d.heat.reduce((a: number[], row: number[]) => a.map((v, h) => v + row[h]), Array(24).fill(0));
  const withCam = l.items.filter((i: any) => i.camera_id && i.level !== "FAIL_SAFE").slice(0, 3);
  const det = await Promise.all(withCam.map((i: any) => api(`/incidents/${i.id}`).catch(() => null)));
  let vlm: any = null;
  for (const x of det) { const e = x && [...(x.events || [])].reverse().find((ev: any) => ev.vlm_text); if (e) { vlm = { inc: x, ev: e }; break; } }
  return { open: o.items as any[], recent: l.items as any[], heat, vlm };
}

export function Dashboard() {
  const { S, config, me, pin, setS, showErr } = useApp();
  const [d] = useData(loadDash);
  const front = config?.cameras.find((c) => c.key === "front") || config?.cameras[0];
  const canAct = me?.role !== "viewer";
  const changeMode = (k: string) => {
    if (k === S.mode) return;
    const go = async (p: string | null) => setS(await api("/mode", { method: "PUT", body: { mode: k, pin: p } }));
    if (k === "home") pin("เปลี่ยนเป็นโหมดอยู่บ้าน", "ลดการป้องกัน: ไม่เปิดไซเรน แจ้งเฉพาะผู้บุกรุก · ต้องใส่ PIN", go); else go(null).catch(showErr);
  };
  const ack = (id: number) => api(`/incidents/${id}/ack`, { method: "POST", body: {} }).catch(showErr);
  const top = d?.open.find((i) => i.status === "open") || d?.open[0];
  const t = S.today, nowH = hourNow();
  const camsOn = Object.values(S.cameras_online || {}) as boolean[];
  const pend = S.pending?.siren_deadline;
  const modeNote = S.mode_source === "user" ? `ตั้งเองเวลา ${fHM(S.mode_set_at)}` : S.mode_source === "schedule" ? "ตามตารางเวลา" : `ตั้งโดยระบบเวลา ${fHM(S.mode_set_at)}`;

  return (
    <div className="grid gap-4 lg:grid-cols-3">
      {/* ภาพกล้องใหญ่ */}
      <section className="lg:col-span-2 flex flex-col gap-4" aria-label={front?.name || "กล้องหน้าบ้าน"}>
        <div className="relative">
        <CameraFeed cam={front} o={{ rounded: "rounded-[28px]", pills: <>
          <span className="pill-glass">{front?.name || "กล้องหน้าบ้าน"}</span>
          <span className="pill-glass"><Lightbulb size={14} />LED {S.spotlight ? "เปิด" : "ปิด"}</span>
          <span className="pill-glass">{MODES[S.mode]?.th}</span>
          {pend && <span className="pill-glass text-[#9a5b00] num">ไซเรนใน {mmss(secsLeft(pend))}</span>}
        </> }} />
        <a href="#/cameras" className="pill-glass absolute right-3 bottom-3 z-20 no-underline">ดูกล้องทั้งหมด <ChevronRight size={14} /></a>
        </div>
        <DeviceStrip />
      </section>

      {/* เหตุการณ์ที่ต้องดู (แบบรายการ Rooms) */}
      <Card title="เหตุการณ์ที่ต้องดู" action={d?.open.length ? <span className="text-muted">{d.open.length} เรื่อง</span> : null} className="flex flex-col">
        <div className="flex flex-col gap-2">
          {top ? (
            <div className={`rounded-3xl p-4 ${top.level === "INTRUDER" ? "bg-red-tint" : top.level === "SUSPICIOUS" ? "bg-amber-tint" : top.level === "FAIL_SAFE" ? "bg-purple-tint" : "bg-canvas"}`}>
              <div className="flex items-center gap-2"><LevelChip level={top.level} /><span className="text-[13px] text-muted">{fHM(top.started_at)} · {SRC[top.source] || top.source}</span></div>
              <b className="block mt-2 text-[16px]">{title(top)}</b>
              <div className="text-[13px] text-muted">{S.siren?.incident_id === top.id ? "ไซเรนกำลังดัง" : S.pending?.incident_id === top.id && pend ? "ไซเรนกำลังนับถอยหลัง" : ST[top.status]}</div>
              <div className="flex gap-2 mt-3 flex-wrap">
                <a className="btn btn-sm" href={`#/incidents/${top.id}`}>ดูหลักฐาน</a>
                {canAct && top.status === "open" && <button className="btn btn-sm btn-solid" onClick={() => ack(top.id)}>รับทราบ</button>}
              </div>
            </div>
          ) : (
            <div className="rounded-3xl bg-canvas p-4 flex items-center gap-3">
              <img src="assets/empty-safe.webp" alt="" className="w-16" />
              <div><b>{S.mode === "home" ? "อยู่บ้าน · ไม่ได้เปิดไซเรน" : S.status === "armed" ? "บ้านปลอดภัย · กำลังเฝ้าระวัง" : "ตรวจสอบสถานะระบบ"}</b>
                <div className="text-[13px] text-muted">{S.camera_online ? "กล้องส่งภาพปกติ" : "กล้องขาดการเชื่อมต่อ"} · {S.esp32_online ? "ไซเรนภายนอกพร้อม" : "ตู้ควบคุมขาดการติดต่อ"}</div></div>
            </div>
          )}
          {(d?.recent || []).filter((i) => !top || i.id !== top.id).slice(0, 3).map((i) => (
            <a key={i.id} href={`#/incidents/${i.id}`} className="row-item no-underline hover:bg-card2">
              <span className="size-2.5 rounded-full" style={{ background: i.level === "INTRUDER" ? "var(--red)" : i.level === "FAIL_SAFE" ? "var(--purple)" : "var(--amber)" }} />
              <span className="flex-1 min-w-0"><b className="block truncate text-[14px]">{title(i)}</b><span className="text-[12px] text-muted">{fDay(i.started_at)} {fHM(i.started_at)}</span></span><ChevronRight size={16} className="text-muted" />
            </a>
          ))}
          {d && !d.recent.length && !top && <Empty>ไม่มีเหตุการณ์ใน 30 วันที่ผ่านมา</Empty>}
        </div>
        <a href="#/incidents" className="btn btn-solid mt-4 w-full">ดูเหตุการณ์ทั้งหมด</a>
      </Card>

      {/* การ์ดอุปกรณ์ (แบบการ์ดหุ่นยนต์ดูดฝุ่น / หลอดไฟในภาพอ้างอิง) */}
      <Card title="ไซเรนภายนอก 12V" action={<span className={`chip ${S.siren ? "bg-red-tint text-red" : pend ? "bg-amber-tint text-amber" : S.esp32_online ? "bg-acc-tint text-acc" : "bg-grey-tint text-grey"}`}>{S.siren ? "กำลังดัง" : pend ? "นับถอยหลัง" : S.esp32_online ? "พร้อมทำงาน" : "ตู้หลุด"}</span>}>
        <div className="flex justify-center py-2"><SirenArt on={!!S.siren} pending={!!pend} size={140} /></div>
        <div className="grid grid-cols-2 gap-2">
          <div className="rounded-2xl bg-canvas px-3 py-2"><b className="num">{S.siren ? mmss(secsLeft(S.siren.ends_at)) : pend ? mmss(secsLeft(pend)) : "–"}</b><div className="text-[12px] text-muted">{S.siren ? "ดับเองใน" : "ดังใน"}</div></div>
          <div className="rounded-2xl bg-canvas px-3 py-2"><b>{S.mode === "away" ? "30 วิ" : "ไม่ดัง"}</b><div className="text-[12px] text-muted">{S.mode === "away" ? "หน่วงก่อนดัง" : "โหมดอยู่บ้าน"}</div></div>
        </div>
        <p className="text-[12px] text-muted mt-3">ไซเรนในตัวกล้องเป็นตัวสำรอง ใช้เมื่อตู้ควบคุมไม่ตอบ</p>
      </Card>

      <Card title="ตู้ควบคุม ESP32" action={<a href="#/settings/esp32" className="text-muted">รายละเอียด</a>}>
        <div className="flex justify-center py-2"><ControlBoxArt power={S.esp32_online} wifi={S.esp32_online} mqtt={S.esp32_online} siren={!!S.siren} size={140} /></div>
        <div className="grid grid-cols-4 gap-1 text-center text-[11px] text-muted">{["ไฟเลี้ยง", "Wi-Fi", "MQTT", "ไซเรน"].map((x) => <span key={x}>{x}</span>)}</div>
        <div className="row-item mt-3 justify-between"><span className="text-sm">การเชื่อมต่อ</span><b className={S.esp32_online ? "text-acc" : "text-red"}>{S.esp32_online ? "ออนไลน์" : "ขาดการติดต่อ"}</b></div>
      </Card>

      <Card title="โหมดการทำงาน" action={S.spotlight ? <span className="chip bg-amber-tint text-amber"><Lightbulb size={13} />LED เปิด</span> : null}>
        <div className="grid grid-cols-2 gap-2" role="group" aria-label="เลือกโหมด">
          {([["home", House], ["away", DoorOpen]] as const).map(([k, Ic]) => (
            <button key={k} type="button" aria-pressed={S.mode === k} disabled={!canAct} onClick={() => changeMode(k)}
              style={{ backgroundImage: `linear-gradient(to top, rgba(10,12,14,.82), rgba(10,12,14,${S.mode === k ? ".25" : ".45"})), url('assets/${k === "home" ? "mode-home-room" : "mode-away-door"}.webp')` }}
              className={`relative overflow-hidden rounded-3xl p-4 text-left text-white cursor-pointer min-h-32 flex flex-col justify-between bg-cover bg-center transition ${S.mode === k ? "ring-[3px] ring-acc ring-offset-2 ring-offset-card" : "grayscale-[.6] opacity-85 hover:opacity-100"}`}>
              <span className="flex items-center justify-between"><span className="pill-glass size-9 grid place-items-center !p-0"><Ic size={18} /></span>
                {S.mode === k ? <span className="chip bg-acc text-acc-ink">ใช้อยู่</span> : k === "home" && <Lock size={14} className="opacity-80" />}</span>
              <span><b className="block">{MODES[k].th}</b><span className="text-[12px] opacity-85">{k === "home" ? "ไม่เปิดไซเรน" : "ไซเรนหลัง 30 วิ"}</span></span>
            </button>))}
        </div>
        <p className="text-[13px] text-muted mt-3"><b className="text-ink">ขณะนี้: {MODES[S.mode]?.th}</b> · {modeNote}<br />{S.mode === "home" ? "บันทึกเหตุ แจ้งเฉพาะผู้บุกรุก ไม่เปิดไซเรน" : "แจ้งเหตุน่าสงสัยและผู้บุกรุก · เปลี่ยนเป็นอยู่บ้านต้องใส่ PIN"}</p>
      </Card>

      {/* กราฟรายชั่วโมง + คำอธิบาย VLM */}
      <Card title="การตรวจจับรายชั่วโมง" action={<span className="text-muted">วันนี้ · {d ? d.heat.reduce((a, b) => a + b, 0) : 0} เรื่อง</span>} className="lg:col-span-2">
        <div className="h-48" aria-label="จำนวนเหตุการณ์แต่ละชั่วโมงของวันนี้ แท่งสีเข้มคือชั่วโมงปัจจุบัน" role="img">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={(d?.heat || Array(24).fill(0)).map((v, h) => ({ h: String(h).padStart(2, "0"), v }))} margin={{ top: 8, right: 0, left: 0, bottom: 0 }}>
              <XAxis dataKey="h" tickLine={false} axisLine={false} interval={5} tick={{ fill: "var(--muted)", fontSize: 12 }} />
              <Tooltip cursor={{ fill: "var(--card2)" }} contentStyle={{ borderRadius: 16, border: "1px solid var(--line)", background: "var(--canvas)", color: "var(--ink)" }} formatter={(v) => [`${v} เรื่อง`, "เหตุการณ์"]} labelFormatter={(l) => `${l}:00`} />
              <Bar dataKey="v" radius={[10, 10, 10, 10]} minPointSize={4}>
                {(d?.heat || Array(24).fill(0)).map((v, h) => <Cell key={h} fill={h === nowH ? "var(--solid)" : v ? "var(--muted)" : "var(--line)"} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Card>
      <Card title="คำอธิบายจาก VLM" action={<span className="text-muted">Qwen3-VL</span>}>
        {d?.vlm ? <>
          <p className="leading-7">{d.vlm.ev.vlm_text}</p>
          <p className="text-[13px] text-muted mt-3">{title(d.vlm.inc)} · {fDay(d.vlm.ev.ts)} {fHM(d.vlm.ev.ts)}{d.vlm.ev.vlm_latency_ms ? ` · ใช้เวลา ${(d.vlm.ev.vlm_latency_ms / 1000).toFixed(1)} วินาที` : ""}</p>
          <a className="btn btn-sm mt-3" href={`#/incidents/${d.vlm.inc.id}`}>ดูเหตุการณ์</a>
        </> : <p className="text-muted">ยังไม่มีผลวิเคราะห์จาก VLM ใน 30 วันที่ผ่านมา</p>}
      </Card>

      <div className="lg:col-span-3"><Tiles>
        <Tile label="เหตุการณ์วันนี้" value={t.incidents} sub={`ผู้บุกรุก ${t.intruders}`} />
        <Tile label="กล้องออนไลน์" value={`${camsOn.filter(Boolean).length}/${camsOn.length || 1}`} sub={S.camera_online ? "กล้องหน้าบ้านปกติ" : "กล้องหน้าบ้านหลุด"} tone={S.camera_online ? "" : "red"} />
        <Tile label="แจ้งเตือนเฉลี่ย" value={<>{t.avg_latency_s ?? "–"}<small className="text-sm text-muted"> วิ</small></>} sub={`แจ้งผิด ${t.false_alarms} ครั้ง`} />
        <div className="card p-5"><QuotaBar used={S.line_quota.used} limit={S.line_quota.limit} /><p className="text-[12px] text-muted mt-2">เริ่มรอบใหม่ใน {daysToQuotaReset()} วัน · <a href="#/settings/notify">ตั้งค่า</a></p></div>
      </Tiles></div>
    </div>
  );
}

const HBMAP: Record<string, string> = { "cam:front": "cam", esp32: "box", pipeline: "server", vlm: "server", disk: "server", db: "server" };

/* แถบอุปกรณ์: สถานะย่อของทุกอุปกรณ์ (ชุดเดียวกับผังหน้าสุขภาพ) · กดแล้วไปหน้าสุขภาพพร้อมเลือกอุปกรณ์นั้น */
function DeviceStrip() {
  const { dev, beats } = useHealth();
  if (!dev) return null;
  const { devs } = dev;
  // จุดสถานะเต้นตาม heartbeat ล่าสุดของอุปกรณ์ (ชุดเดียวกับหน้าสุขภาพ)
  const last = (id: string) => Math.max(0, ...Object.entries(HBMAP).filter(([, v]) => v === id).map(([c]) => (beats[c] || []).at(-1) || 0));
  const bad = devs.filter((d) => d.st === "down" || d.st === "degraded");
  const open = (id: string) => { sessionStorage.setItem("health.sel", id); location.hash = "#/health"; };
  return (
    <section className="card p-5" aria-label="สถานะอุปกรณ์">
      <div className="flex items-center justify-between gap-2 mb-3">
        <b className="text-[17px]">{bad.length ? `อุปกรณ์มีปัญหา ${bad.length} ชิ้น` : "ทุกอุปกรณ์ทำงานปกติ"}</b>
        <a href="#/health" className="text-[13px] text-muted no-underline hover:underline inline-flex items-center">ดูผังระบบ <ChevronRight size={14} /></a>
      </div>
      <div className="flex flex-wrap gap-2">{devs.map((d) => (
        <button key={d.id} type="button" onClick={() => open(d.id)} title={d.chip} aria-label={`${d.name}: ${d.chip}`}
          className={`row-item !py-2 !px-3 flex items-center gap-2 hover:bg-card2 ${d.st === "down" ? "ring-2 ring-red/60" : ""}`}>
          <img src={d.img} alt="" className={`size-8 object-contain ${d.st === "down" && d.id !== "siren" ? "grayscale opacity-60" : ""}`} />
          <span className="text-sm font-medium">{d.short}</span>
          <span key={last(d.id)} className="size-2 rounded-full nm-lub" style={{ background: TONE[d.st] }} />
        </button>))}</div>
    </section>
  );
}
