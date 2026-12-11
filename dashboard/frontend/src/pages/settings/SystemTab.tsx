/* ระบบ (เจ้าของบ้าน): ออกจากระบบเอง · watchdog รีสตาร์ทอัตโนมัติ · อุปกรณ์และบริการ · ประวัติรีสตาร์ท · บันทึกการแก้ไข */
import { useEffect, useState } from "react";
import { Lock, RefreshCw } from "lucide-react";
import { api } from "../../lib/api";
import { MODES } from "../../lib/labels";
import { clone } from "../../lib/store";
import { fSec, fWhen } from "../../lib/time";
import { useApp } from "../../state";
import { Card, Loading, Note, NumField, SaveRow, Switch } from "../../components/ui";

const WD_GROUPS: [string, string][] = [["camera", "กล้อง"], ["pipeline", "ตัวตรวจจับ (YOLO)"], ["vlm", "ตัวยืนยันภาพ (VLM)"], ["esp32", "ตู้ควบคุม ESP32"]];
const WD_STATUS: Record<string, [string, string]> = { simulated: ["bg-grey-tint text-grey", "จำลอง"], no_executor: ["bg-amber-tint text-amber", "ยังไม่มีตัวรับคำสั่ง"], sent: ["bg-acc-tint text-acc", "ส่งคำสั่งแล้ว"], skipped_limit: ["bg-red-tint text-red", "หยุดรีสตาร์ทเอง"] };
const AUD_ACT: Record<string, string> = {
  login: "เข้าสู่ระบบ", "auth.login_fail": "เข้าสู่ระบบไม่สำเร็จ", "auth.password_fail": "ใส่รหัสผ่านเดิมผิด", "auth.password_change": "เปลี่ยนรหัสผ่าน", "auth.pin_change": "เปลี่ยน PIN",
  "auth.pin_fail": "ใส่ PIN ผิด", "auth.lockout": "ล็อก PIN ชั่วคราว", "camera.add": "เพิ่มกล้อง", "camera.update": "แก้ไขกล้อง", "camera.delete": "ลบกล้อง",
  "zone.update": "แก้ไขพื้นที่", "settings.update": "แก้ไขการตั้งค่า", "schedule.update": "แก้ตารางโหมด", "mode.change": "เปลี่ยนโหมด", "siren.silence": "ปิดไซเรน", "siren.cancel": "ยกเลิกไซเรน",
  "incident.ack": "รับทราบเหตุการณ์", "incident.resolve": "ปิดเหตุการณ์", "incident.feedback": "ระบุผลตรวจสอบ", "user.create": "เพิ่มผู้ใช้", "user.update": "แก้ไขผู้ใช้",
  "report.export": "ส่งออกรายงาน (ระบบเดิม)", "watchdog.update": "ตั้งค่า watchdog", "watchdog.restart": "สั่งรีสตาร์ท", "esp32.command": "สั่งงานตู้ควบคุม", "notify.test": "ทดสอบส่ง LINE",
};
const AUD_GROUPS: [string, string][] = [["", "ทั้งหมด"], ["auth", "การเข้าใช้"], ["mode", "โหมด"], ["siren", "ไซเรน"], ["incident", "เหตุการณ์"], ["camera", "กล้อง"], ["zone", "พื้นที่"], ["settings", "ค่าระบบ"], ["user", "ผู้ใช้"], ["watchdog", "watchdog"]];

export function SystemTab() {
  const { me, config, sysCfg, setSysCfg, pin, toast, showErr } = useApp();
  const [wd, setWd] = useState<any>(null); const [wdr, setWdr] = useState<any>(null);
  const [audit, setAudit] = useState<any>(null); const [group, setGroup] = useState("");
  const [sys, setSys] = useState<any>(null);
  const loadWd = () => api("/watchdog").then((r) => { setWd(r); setWdr(clone(r.config)); });
  const loadAudit = async (more = false) => {
    const before = more && audit?.items.length ? `&before=${audit.items[audit.items.length - 1].id}` : "";
    const r = await api(`/audit?limit=40${group ? `&group=${group}` : ""}${before}`);
    setAudit(more && audit ? { items: [...audit.items, ...r.items], has_more: r.has_more } : r);
  };
  useEffect(() => { loadWd().catch(showErr); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadAudit().catch(showErr); }, [group]); // eslint-disable-line react-hooks/exhaustive-deps
  if (me?.role !== "owner") return <p className="text-muted">เฉพาะเจ้าของบ้าน</p>;
  if (!wd || !wdr || !audit) return <Loading />;
  const sd = sys ?? sysCfg ?? { idle_logout_min: 0 };
  const changed = JSON.stringify(wdr) !== JSON.stringify(wd.config);
  const reducing = (wd.config.enabled && !wdr.enabled) || Object.entries(wdr.targets).some(([k, v]) => wd.config.targets[k] && !v);
  const camName = (k: string) => config?.cameras.find((c) => c.key === k)?.name || k;
  const label = (comp: string) => wd.components.find((c: any) => c.component === comp)?.label || (comp.startsWith("cam:") ? camName(comp.slice(4)) : comp);
  const saveWd = () => { const go = async (p: string | null) => { const r = await api("/watchdog", { method: "PUT", body: { ...wdr, pin: p } }); setWd(r); setWdr(clone(r.config)); loadAudit(); toast({ app: "sys", title: "บันทึกค่า watchdog แล้ว" }); };
    reducing ? pin("บันทึกค่า watchdog", "ปิด watchdog หรือเลิกดูแลอุปกรณ์บางกลุ่ม ถือเป็นการลดการป้องกัน ต้องใส่ PIN", go) : go(null).catch(showErr); };
  const restart = (comp: string) => pin(`รีสตาร์ท ${label(comp)}`, "ระหว่างรีสตาร์ทอุปกรณ์นี้จะไม่เฝ้าระวังชั่วคราว ยืนยันด้วย PIN", async (p) => {
    const r = await api("/watchdog/restart", { method: "POST", body: { component: comp, pin: p } }); await Promise.all([loadWd(), loadAudit()]);
    toast({ app: "sys", title: `ขอรีสตาร์ท ${label(comp)} แล้ว`, body: r.status === "simulated" ? "โหมดสาธิต: บันทึกคำขอแต่ไม่ได้สั่งอุปกรณ์จริง" : "ยังไม่มีตัวรับคำสั่ง ระบบบันทึกคำขอไว้" }); });
  const detail = (a: any) => { const m = a.meta || {}, t = a.target;
    switch (a.action) {
      case "mode.change": return `${MODES[m.from]?.th || m.from || "?"} → ${MODES[t]?.th || t}`;
      case "camera.update": return `${camName(t)}${m.enabled === false ? " · ปิดใช้งาน" : ""}`;
      case "zone.update": return `${camName(t)} · ${m.count} พื้นที่`;
      case "incident.ack": case "incident.resolve": return `เหตุการณ์ #${t}`;
      case "incident.feedback": return `เหตุการณ์ #${t} · ${m.verdict === "false_positive" ? "แจ้งผิด" : m.verdict === "true_positive" ? "ถูกต้อง" : m.verdict || ""}`;
      case "settings.update": return t === "detection" ? "ค่าการตรวจจับ" : t === "line_enabled" ? `ส่ง LINE: ${m.value ? "เปิด" : "ปิด"}` : t || "";
      case "watchdog.restart": return label(t);
      case "watchdog.update": return m.enabled === false ? "ปิด watchdog" : `รอ ${fSec(m.after_sec)} · สูงสุด ${m.max_per_hour} ครั้ง/ชม.`;
      default: return m.deleted_user ? `บัญชีที่ลบแล้ว: ${m.deleted_user}` : t || "";
    } };
  const stateChip = (c: any) => c.state === "ok" ? <span className="chip bg-acc-tint text-acc">ปกติ</span> : c.state === "bad" ? <span className="chip bg-red-tint text-red">เงียบ {fSec(c.bad_for_s)}</span> : <span className="chip bg-grey-tint text-grey">ยังไม่เคยติดต่อ</span>;
  return (
    <div className="flex flex-col gap-4">
      <Card title="การใช้งาน">
        <div className="max-w-md"><NumField label="ออกจากระบบเองเมื่อไม่ได้ใช้งาน" unit="นาที" value={sd.idle_logout_min} min={0} max={240} help="0 = ไม่ออกเอง · เตือนก่อน 1 นาที · หน้าแดชบอร์ดที่เปิดค้างเป็นจอแสดงผลก็ออกเหมือนกัน" onChange={(v) => setSys({ ...sd, idle_logout_min: v })} /></div>
        <SaveRow changed={JSON.stringify(sd) !== JSON.stringify(sysCfg)} onReset={() => setSys(null)} onSave={() => api("/settings/system", { method: "PUT", body: sd }).then((r) => { setSysCfg(r); setSys(null); toast({ app: "sys", title: "บันทึกค่าระบบแล้ว" }); }).catch(showErr)} />
      </Card>
      <Card title="Watchdog รีสตาร์ทอัตโนมัติ" action={<span className={`chip ${wd.config.enabled ? "bg-acc-tint text-acc" : "bg-grey-tint text-grey"}`}>{wd.config.enabled ? "เปิดอยู่" : "ปิดอยู่"}</span>}>
        <Note>{wd.executor === "simulated" ? "โหมดสาธิต: ระบบบันทึกคำขอรีสตาร์ทไว้ แต่ไม่ได้สั่งอุปกรณ์จริง" : "ยังไม่ได้ต่อตัวรับคำสั่ง (MQTT ไปตู้ควบคุม, Docker สำหรับตัวตรวจจับ) ระบบจึงบันทึกคำขอไว้เท่านั้น"}</Note>
        <div className="flex items-center gap-4 py-3"><div className="flex-1"><b>รีสตาร์ทเองเมื่ออุปกรณ์ค้าง</b><div className="text-[13px] text-muted">ปิดแล้วอุปกรณ์ที่ค้างจะไม่มีใครกู้จนกว่าจะมีคนมาดู · ปิดต้องใส่ PIN</div></div><Switch checked={wdr.enabled} label="เปิด watchdog" onChange={(v) => setWdr({ ...wdr, enabled: v })} /></div>
        <div className="grid gap-4 md:grid-cols-2">
          <label className="flex flex-col gap-1.5"><span className="label">รีสตาร์ทเมื่อเงียบนานเกิน</span><select className="input" value={wdr.after_sec} onChange={(e) => setWdr({ ...wdr, after_sec: +e.target.value })}>{[60, 120, 300, 600, 1800].map((s) => <option key={s} value={s}>{fSec(s)}</option>)}</select></label>
          <NumField label="รีสตาร์ทเองได้ไม่เกิน" unit="ครั้งต่อชั่วโมงต่ออุปกรณ์" value={wdr.max_per_hour} min={1} max={10} onChange={(v) => setWdr({ ...wdr, max_per_hour: v })} />
        </div>
        <div className="mt-3"><span className="label">ใช้กับ</span><div className="flex flex-wrap gap-2 mt-2">{WD_GROUPS.map(([k, v]) => <button key={k} aria-pressed={!!wdr.targets[k]} onClick={() => setWdr({ ...wdr, targets: { ...wdr.targets, [k]: !wdr.targets[k] } })}
          className={`min-h-9 rounded-full px-4 text-sm cursor-pointer ${wdr.targets[k] ? "bg-solid text-solid-ink" : "bg-canvas border border-line"}`}>{v}</button>)}</div>
          <p className="text-[13px] text-muted mt-2">ครบจำนวนครั้งแล้วระบบหยุดรีสตาร์ทเอง และบันทึกให้คนตรวจแทน กันอุปกรณ์รีสตาร์ทวนไม่จบ</p></div>
        <div className="flex gap-2 mt-3"><button className="btn" disabled={!changed} onClick={() => setWdr(clone(wd.config))}>ยกเลิกการแก้</button><button className="btn btn-solid" disabled={!changed} onClick={saveWd}>{reducing && <Lock size={16} />}บันทึก{reducing ? " (ใส่ PIN)" : ""}</button></div>
      </Card>
      <Card title="อุปกรณ์และบริการ" action={<span className="text-muted">รีสตาร์ทด้วยตัวเองต้องใส่ PIN</span>}>
        <div className="overflow-x-auto"><table className="tbl"><thead><tr><th>อุปกรณ์</th><th>สถานะ</th><th>ติดต่อล่าสุด</th><th>รีสตาร์ทเองใน 1 ชม.</th><th>รีสตาร์ทล่าสุด</th><th aria-label="สั่งงาน"></th></tr></thead><tbody>
          {wd.components.map((c: any) => <tr key={c.component}><td><b>{c.label}</b><div className="text-[12px] text-muted">{c.component}</div></td><td>{stateChip(c)}</td><td className="num">{c.age_s == null ? "–" : `${fSec(c.age_s)}ที่แล้ว`}</td><td className="num">{c.restarts_last_hour} / {wd.config.max_per_hour}</td><td>{c.last_restart ? fWhen(c.last_restart) : "–"}</td>
            <td><button className="btn btn-sm" onClick={() => restart(c.component)}><RefreshCw size={14} />รีสตาร์ท</button></td></tr>)}</tbody></table></div>
      </Card>
      <Card title="ประวัติรีสตาร์ท" action={wd.log.length ? <span className="text-muted">{wd.log.length} ครั้งล่าสุด</span> : null}>
        {wd.log.length ? <div className="overflow-x-auto"><table className="tbl"><thead><tr><th>เวลา</th><th>อุปกรณ์</th><th>สั่งโดย</th><th>ผล</th><th>สาเหตุ</th></tr></thead><tbody>
          {wd.log.map((r: any, i: number) => <tr key={i}><td className="num whitespace-nowrap">{fWhen(r.ts)}</td><td>{label(r.component)}</td><td>{r.kind === "auto" ? "watchdog" : r.by || "ผู้ใช้"}</td><td><span className={`chip ${WD_STATUS[r.status]?.[0] || "bg-grey-tint text-grey"}`}>{WD_STATUS[r.status]?.[1] || r.status}</span></td><td className="text-[13px]">{r.reason || ""}</td></tr>)}</tbody></table></div>
          : <p className="text-muted">ยังไม่เคยรีสตาร์ท</p>}
      </Card>
      <Card title="บันทึกการแก้ไข" action={<span className="text-muted">ใครทำอะไร เมื่อไร</span>}>
        <div className="flex flex-wrap gap-2 mb-3" role="group" aria-label="กรองตามหมวด">{AUD_GROUPS.map(([k, v]) => <button key={k} aria-pressed={group === k} onClick={() => setGroup(k)} className={`min-h-9 rounded-full px-4 text-sm cursor-pointer ${group === k ? "bg-solid text-solid-ink" : "bg-canvas border border-line"}`}>{v}</button>)}</div>
        {audit.items.length ? <div className="overflow-x-auto"><table className="tbl"><thead><tr><th>เวลา</th><th>ผู้ใช้</th><th>การกระทำ</th><th>รายละเอียด</th><th>IP</th></tr></thead><tbody>
          {audit.items.map((a: any) => <tr key={a.id} className={/fail|lockout/.test(a.action) ? "bg-amber-tint" : ""}><td className="num whitespace-nowrap">{fWhen(a.ts)}</td><td>{a.user || <span className="text-muted">{a.meta?.deleted_user ? "บัญชีที่ลบแล้ว" : "ระบบ"}</span>}</td><td className="font-medium">{AUD_ACT[a.action] || a.action}</td><td>{detail(a)}</td><td className="text-[12px] text-muted">{a.ip || ""}</td></tr>)}</tbody></table></div>
          : <p className="text-muted">ยังไม่มีบันทึกในหมวดนี้</p>}
        {audit.has_more && <button className="btn mt-3" onClick={() => loadAudit(true).catch(showErr)}>โหลดเพิ่ม</button>}
      </Card>
    </div>
  );
}
