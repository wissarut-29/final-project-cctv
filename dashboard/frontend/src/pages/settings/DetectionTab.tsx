/* ค่าการตรวจจับ: ส่งให้ pipeline ทาง /internal/config ทุกครั้งที่บันทึก · บันทึกต้องใส่ PIN */
import { useEffect, useState } from "react";
import { Lock } from "lucide-react";
import { api } from "../../lib/api";
import { OBJ_TH } from "../../lib/labels";
import { useApp } from "../../state";
import { Card, Note } from "../../components/ui";

const FIELDS: [string, string, string, number, number, number, string][] = [
  ["dwell_sec_default", "ยืนวนเวียนเกินกี่วินาทีจึงน่าสงสัย", "วินาที", 10, 600, 5, "ค่ากลางของพื้นที่เฝ้าระวัง (ตั้งแยกรายพื้นที่ได้)"],
  ["siren_delay_sec", "หน่วงก่อนเปิดไซเรนภายนอก", "วินาที", 10, 180, 5, "เล่มกำหนด 30 วินาที · ยกเลิกได้ด้วย PIN ระหว่างนับถอยหลัง"],
  ["vlm_timeout_sec", "รอผล VLM นานสุด", "วินาที", 3, 25, 1, "ต้องน้อยกว่าเวลาหน่วงไซเรน · VLM ไม่ตอบ = ถือเป็นผู้บุกรุก"],
  ["min_confidence", "ความมั่นใจขั้นต่ำของตัวตรวจจับ", "", 0.2, 0.95, 0.05, "สูงขึ้น = แจ้งผิดน้อยลง แต่อาจพลาดคนที่อยู่ไกลหรือมืด"],
  ["confirm_frames", "ต้องเห็นต่อเนื่องกี่เฟรมจึงยืนยัน", "เฟรม", 1, 30, 1, "กันไฟหน้ารถหรือแมลงที่ผ่านแค่เฟรมเดียว"],
  ["siren_max_sec", "ไซเรนดับเองเมื่อครบ", "วินาที", 30, 600, 10, "ไม่ขึ้นกับคำสั่งปิด"],
];

export function DetectionTab() {
  const { config, me, pin, reloadConfig, toast } = useApp();
  const own = me?.role === "owner";
  const [d, setD] = useState<any>({ ...config!.detection });
  useEffect(() => setD({ ...config!.detection }), [config]);
  const changed = JSON.stringify(d) !== JSON.stringify(config!.detection);
  const save = () => pin("บันทึกค่าการตรวจจับ", "ค่าการตรวจจับมีผลกับการแจ้งเตือน ต้องใส่ PIN", async (p) => {
    const keys = [...FIELDS.map((f) => f[0]), "model", "iou", "track_cooldown_sec", "classes"];
    await api("/settings/detection", { method: "PUT", body: { ...Object.fromEntries(keys.map((k) => [k, d[k]])), pin: p } });
    await reloadConfig(); toast({ app: "sys", title: "บันทึกค่าการตรวจจับแล้ว" });
  });
  return (
    <Card title="ค่าการตรวจจับ" action={<span className="text-muted">ตัวตรวจจับใช้ฉบับที่ {config!.version}</span>}>
      <div className="flex flex-col gap-1">
        {FIELDS.map(([k, label, unit, min, max, step, help]) => (
          <div key={k} className="grid gap-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] items-center py-3 border-b border-line">
            <div><label htmlFor={`d-${k}`} className="font-medium">{label}</label><p className="text-[13px] text-muted">{help}</p></div>
            <div className="flex items-center gap-3">
              <input type="range" min={min} max={max} step={step} value={d[k]} disabled={!own} aria-label={label} className="flex-1 accent-[var(--solid)]" onChange={(e) => setD({ ...d, [k]: +e.target.value })} />
              <input id={`d-${k}`} className="input num w-24" type="number" min={min} max={max} step={step} value={d[k]} disabled={!own} onChange={(e) => setD({ ...d, [k]: +e.target.value })} /><span className="text-[13px] text-muted w-12">{unit}</span>
            </div>
          </div>))}
        <fieldset className="mt-4 rounded-3xl bg-canvas p-4 grid gap-3 md:grid-cols-3"><legend className="px-2 text-sm font-semibold">ตัวตรวจจับ (ส่งให้ pipeline)</legend>
          <label className="flex flex-col gap-1.5"><span className="label">โมเดล</span><select className="input" value={d.model} disabled={!own} onChange={(e) => setD({ ...d, model: e.target.value })}>{[["yolo11n", "YOLO11n (เร็วสุด)"], ["yolo11s", "YOLO11s"], ["yolo11m", "YOLO11m (แม่นสุด)"]].map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          <label className="flex flex-col gap-1.5"><span className="label">ตัดกรอบซ้อน (IoU)</span><input className="input num" type="number" min={0.2} max={0.9} step={0.05} value={d.iou} disabled={!own} onChange={(e) => setD({ ...d, iou: +e.target.value })} /></label>
          <label className="flex flex-col gap-1.5"><span className="label">คนเดิมไม่สร้างเหตุซ้ำภายใน (วินาที)</span><input className="input num" type="number" min={0} max={600} step={5} value={d.track_cooldown_sec} disabled={!own} onChange={(e) => setD({ ...d, track_cooldown_sec: +e.target.value })} /></label>
        </fieldset>
        <fieldset className="mt-3 rounded-3xl bg-canvas p-4"><legend className="px-2 text-sm font-semibold">วัตถุที่ตรวจจับ (เล่ม 1.3.2 ข้อ 3)</legend>
          <div className="flex flex-wrap gap-2">{Object.entries(OBJ_TH).map(([k, v]) => { const on = (d.classes || []).includes(k);
            return <button key={k} type="button" aria-pressed={on} disabled={!own || k === "person"} onClick={() => setD({ ...d, classes: on ? d.classes.filter((x: string) => x !== k) : [...d.classes, k] })}
              className={`min-h-9 rounded-full px-4 text-sm cursor-pointer ${on ? "bg-solid text-solid-ink" : "bg-card border border-line"}`}>{v}</button>; })}</div>
        </fieldset>
        <div className="mt-3"><Note>ค่าตัวตรวจจับส่งให้ pipeline ทาง /internal/config ทุกครั้งที่บันทึก · ต้องตรวจจับบุคคลเสมอ</Note></div>
        {own && <div className="flex gap-2 mt-3"><button className="btn" disabled={!changed} onClick={() => setD({ ...config!.detection })}>ยกเลิกการแก้</button><button className="btn btn-solid" disabled={!changed} onClick={save}><Lock size={16} />บันทึก (ใส่ PIN)</button></div>}
      </div>
    </Card>
  );
}
