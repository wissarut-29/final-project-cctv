/* ข้อมูลและการเก็บ (เจ้าของบ้าน): จำนวนข้อมูล · ระยะเก็บ (ลดต้องใส่ PIN) · ล้างข้อมูล (PIN · ย้อนกลับไม่ได้) */
import { useState } from "react";
import { Trash2 } from "lucide-react";
import { api } from "../../lib/api";
import { fBytes, fWhen } from "../../lib/time";
import { useData } from "../../lib/useData";
import { useApp } from "../../state";
import { Card, Loading, NumField, SaveRow, SwRow } from "../../components/ui";

export function DataTab() {
  const { me, pin, toast, showErr } = useApp();
  const [d, , setD] = useData(() => api("/data/stats"), [], false);
  const [r, setR] = useState<any>(null);
  if (me?.role !== "owner") return <p className="text-muted">เฉพาะเจ้าของบ้าน</p>;
  if (!d) return <Loading />;
  const rd = r ?? d.retention;
  const changed = JSON.stringify(rd) !== JSON.stringify(d.retention);
  const reducing = ["incidents_days", "notify_log_days", "audit_days"].some((k) => rd[k] < d.retention[k]);
  const save = () => { const go = async (p: string | null) => { setD(await api("/settings/retention", { method: "PUT", body: { ...rd, pin: p } })); setR(null); toast({ app: "sys", title: "บันทึกระยะเก็บข้อมูลแล้ว" }); };
    reducing ? pin("ลดระยะเก็บข้อมูล", "หลักฐานเก่าจะถูกลบเร็วขึ้น ต้องใส่ PIN", go) : go(null).catch(showErr); };
  const purge = (scope: string) => pin(scope === "test" ? "ลบฉากทดสอบ" : "ลบข้อมูลที่เกินกำหนด", scope === "test" ? `ลบเหตุจากฉากทดสอบ ${d.counts.test_incidents} เรื่อง ย้อนกลับไม่ได้` : "ลบตามระยะเก็บที่ตั้งไว้ ย้อนกลับไม่ได้", async (p) => {
    const x = await api("/data/purge", { method: "POST", body: { scope, pin: p } }); setD(x.stats); toast({ app: "sys", title: "ลบข้อมูลแล้ว", body: `เหตุการณ์ ${x.incidents} · แจ้งเตือน ${x.notifications} · บันทึก ${x.audit}` }); });
  const exp = d.expired;
  return (
    <div className="flex flex-col gap-4">
      <Card title="ข้อมูลในระบบตอนนี้" action={<span className="text-muted">ขนาดฐานข้อมูล {fBytes(d.db_bytes)}</span>}>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">{[[d.counts.incidents, `เหตุการณ์ (ฉากทดสอบ ${d.counts.test_incidents})`], [d.counts.events, "เหตุย่อย"], [d.counts.notifications, "ประวัติการแจ้งเตือน"], [d.counts.audit, "บันทึกการแก้ไข"]].map(([v, l]) => <div key={l} className="rounded-2xl bg-canvas p-4"><b className="tile-v">{v}</b><div className="text-[13px] text-muted">{l}</div></div>)}</div>
        <p className="text-[13px] text-muted mt-3">เหตุการณ์เก่าสุด {fWhen(d.oldest_incident)} · ล้างล่าสุด {d.last_purge ? `${fWhen(d.last_purge.at)} (ลบเหตุการณ์ ${d.last_purge.incidents} เรื่อง)` : "ยังไม่เคย"}</p>
      </Card>
      <Card title="ระยะเก็บข้อมูล">
        <div className="grid gap-4 md:grid-cols-3">
          <NumField label="เก็บเหตุการณ์และหลักฐาน" unit="วัน" value={rd.incidents_days} min={7} max={3650} help={`เกินกำหนดตอนนี้ ${exp.incidents} เรื่อง`} onChange={(v) => setR({ ...rd, incidents_days: v })} />
          <NumField label="เก็บประวัติแจ้งเตือนและรีสตาร์ท" unit="วัน" value={rd.notify_log_days} min={7} max={3650} help={`เกินกำหนดตอนนี้ ${exp.notifications} รายการ`} onChange={(v) => setR({ ...rd, notify_log_days: v })} />
          <NumField label="เก็บบันทึกการแก้ไข" unit="วัน" value={rd.audit_days} min={30} max={3650} help={`เกินกำหนดตอนนี้ ${exp.audit} รายการ`} onChange={(v) => setR({ ...rd, audit_days: v })} />
        </div>
        <SwRow title="ล้างข้อมูลที่เกินกำหนดเองทุกวัน 03:00" help="ปิดไว้ถ้าต้องการเก็บไว้ตรวจก่อนลบเอง" checked={rd.auto_purge} onChange={(v) => setR({ ...rd, auto_purge: v })} />
        <SaveRow changed={changed} needPin={reducing} onReset={() => setR(null)} onSave={save} />
      </Card>
      <Card title="ล้างข้อมูล" action={<span className="text-muted">ต้องใส่ PIN · ย้อนกลับไม่ได้</span>}>
        <div className="flex flex-col gap-2">
          <div className="row-item flex-wrap"><div className="flex-1 min-w-[220px]"><b>ลบข้อมูลที่เกินระยะเก็บตอนนี้</b><p className="text-[13px] text-muted">ตามค่าที่บันทึกไว้ด้านบน · เหตุการณ์ {exp.incidents} เรื่อง, แจ้งเตือน {exp.notifications}, บันทึกการแก้ไข {exp.audit}</p></div>
            <button className="btn" disabled={!(exp.incidents + exp.notifications + exp.audit)} onClick={() => purge("expired")}><Trash2 size={16} />ลบที่เกินกำหนด</button></div>
          <div className="row-item flex-wrap"><div className="flex-1 min-w-[220px]"><b>ลบเฉพาะฉากทดสอบ</b><p className="text-[13px] text-muted">ล้างเหตุจากแผงนำเสนอ {d.counts.test_incidents} เรื่อง ไม่แตะเหตุจริง</p></div>
            <button className="btn btn-danger" disabled={!d.counts.test_incidents} onClick={() => purge("test")}><Trash2 size={16} />ลบฉากทดสอบ</button></div>
        </div>
      </Card>
    </div>
  );
}
