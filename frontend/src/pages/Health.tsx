/* สุขภาพระบบ: แผ่นสถานะ 4 ช่อง (มีภาพอุปกรณ์) + ตารางส่วนประกอบจาก heartbeat */
import { api } from "../lib/api";
import { COMP } from "../lib/labels";
import { useData } from "../lib/useData";
import { useApp } from "../state";
import { CameraArt, ControlBoxArt } from "../components/art";
import { Card, Loading, Note } from "../components/ui";

const ST_TH: Record<string, [string, string]> = { ok: ["ปกติ", "bg-acc-tint text-acc"], unknown: ["ยังไม่เคยรายงาน", "bg-grey-tint text-grey"], degraded: ["ช้ากว่าปกติ", "bg-amber-tint text-amber"], down: ["ขาดการติดต่อ", "bg-red-tint text-red"] };

export function Health() {
  const { S } = useApp();
  const [h] = useData(() => api("/health"));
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
  return (
    <>
      <section className="card relative overflow-hidden min-h-44 bg-cover bg-center text-white flex items-end" aria-label="สรุปสุขภาพระบบ"
        style={{ backgroundImage: "linear-gradient(100deg, rgba(10,12,14,.78) 0%, rgba(10,12,14,.35) 55%, rgba(10,12,14,.05) 100%), url('assets/health-house-wall.webp')", backgroundPosition: "center 42%" }}>
        <div className="p-6 flex flex-col gap-3">
          <div><b className="text-[22px] block">{h.vision_ok && h.siren_box_ok ? "ระบบทำงานครบทุกส่วน" : "มีบางส่วนต้องตรวจ"}</b>
            <span className="text-sm opacity-85">{h.vision_ok ? "ทางภาพใช้ได้" : "ทางภาพใช้ไม่ได้"} · {h.siren_box_ok ? "ไซเรนภายนอกพร้อม" : "ตู้ควบคุมขาดการติดต่อ"}</span></div>
          <div className="flex flex-wrap gap-2">
            <span className="pill-glass">กล้อง {ST_TH[camS]?.[0]}</span><span className="pill-glass">AI {ST_TH[ai]?.[0]}</span><span className="pill-glass">ตู้ควบคุม {ST_TH[espS]?.[0]}</span>
          </div>
        </div>
      </section>
      <div className="grid gap-4 grid-cols-2 lg:grid-cols-4">
        <div className="card p-5 flex flex-col items-center text-center"><CameraArt online={camS === "ok"} led={S.spotlight} size={92} /><b className="mt-2">กล้องหน้าบ้าน</b>{chip(camS)}<span className="text-[12px] text-muted mt-1">{cam.age_s != null ? `ล่าสุด ${cam.age_s} วินาทีที่แล้ว` : "รอสัญญาณ"}</span></div>
        <div className="card p-5 flex flex-col items-center text-center"><div className="size-[92px] grid place-items-center rounded-3xl bg-canvas text-3xl font-bold">AI</div><b className="mt-2">ตัวตรวจจับ + VLM</b>{chip(ai)}<span className="text-[12px] text-muted mt-1">YOLO + Qwen3-VL</span></div>
        <div className="card p-5 flex flex-col items-center text-center"><ControlBoxArt power={espS === "ok"} wifi={espS === "ok"} mqtt={espS === "ok"} siren={!!S.siren} size={92} /><b className="mt-2">ตู้ควบคุมไซเรน</b>{chip(espS)}<span className="text-[12px] text-muted mt-1">{h.siren_box_ok ? "ไซเรนภายนอกพร้อม" : "ใช้ไซเรนกล้องสำรอง"}</span></div>
        <div className="card p-5 flex flex-col items-center text-center"><div className="size-[92px] grid place-items-center rounded-3xl bg-[#06C755] text-white font-bold">LINE</div><b className="mt-2">การแจ้งเตือน LINE</b>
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
