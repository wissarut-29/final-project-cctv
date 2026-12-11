/* การแจ้งเตือน: LINE อย่างเดียว · ตารางส่งเมื่อไร (ตามเล่ม) · ลดการแจ้งซ้ำ · เสียงบนเครื่องนี้ */
import { useState } from "react";
import { Bell, Send } from "lucide-react";
import { api } from "../../lib/api";
import { load, save } from "../../lib/store";
import { SOUNDS, playAlertSound, soundPref } from "../../lib/sound";
import { useData } from "../../lib/useData";
import { useApp } from "../../state";
import { Card, Loading, Note, NumField, QuotaBar, SaveRow, SwRow, Tile, Tiles } from "../../components/ui";

export function NotifyTab() {
  const { me, config, pin, toast, showErr } = useApp();
  const own = me?.role === "owner";
  const [n, reload, setN] = useData(() => api("/settings/notify"), [], false);
  const [prefs, , setPrefs] = useData(() => api("/settings/notify_prefs"), [], false);
  const [pd, setPd] = useState<any>(null);
  const [sp, setSp] = useState(soundPref());
  if (!n || !prefs) return <Loading />;
  const d = pd ?? prefs, det = config?.detection || {};
  const setSound = (k: string, v: any) => { const x = { ...load("sound", sp), [k]: v }; save("sound", x); setSp(x); };
  const toggleLine = (on: boolean) => {
    const go = async (p: string | null) => { setN(await api("/settings/notify", { method: "PUT", body: { line_enabled: on, pin: p } })); toast({ app: "sys", title: on ? "เปิดส่ง LINE แล้ว" : "ปิดส่ง LINE แล้ว", body: on ? "" : "จะไม่มีการแจ้งเตือนเข้ามือถือจนกว่าจะเปิดอีกครั้ง" }); };
    on ? go(null).catch(showErr) : pin("ปิดส่ง LINE", "LINE เป็นช่องทางแจ้งเตือนเดียว ปิดแล้วจะไม่มีการแจ้งเตือนเข้ามือถือเลย ต้องใส่ PIN", go);
  };
  const test = async () => { try { const r = await api("/settings/notify/test", { method: "POST", body: { channel: "line" } }); reload();
    toast({ app: "line", title: r.status === "sent" ? `ส่งข้อความทดสอบถึง ${r.recipients} คนแล้ว` : r.status === "dry_run" ? "จำลองการส่งแล้ว" : "ส่งไม่สำเร็จ", body: r.error || "" }); } catch (e) { showErr(e); } };
  return (
    <div className="flex flex-col gap-4">
      <Tiles>
        <Tile label="LINE" value={n.line_enabled ? "เปิดอยู่" : "ปิดอยู่"} sub={n.line_configured ? "ตั้งค่า token แล้ว" : "ตอนนี้จำลองการส่ง"} tone={n.line_enabled ? "ok" : "red"} />
        <Tile label="โควตาเดือนนี้" value={`${n.line_quota.used}/${n.line_quota.limit}`} sub={`กันส่งรัวไม่เกิน ${n.line_max_per_hour ?? 10} ข้อความ/ชม.`} tone={n.line_quota.used >= n.line_quota.limit ? "red" : ""} />
        <Tile label="ไซเรนอัตโนมัติ" value={`${det.siren_delay_sec ?? 30} วิ`} sub="เฉพาะผู้บุกรุก · โหมดไม่อยู่บ้าน · ยกเลิกได้ด้วย PIN" />
        <Tile label="ช่องทาง" value="LINE" sub="ช่องทางแจ้งเตือนเดียวของระบบ" />
      </Tiles>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="แจ้งเตือน LINE" action={<span className={`chip ${n.line_configured ? "bg-acc-tint text-acc" : "bg-grey-tint text-grey"}`}>{n.line_configured ? "ตั้งค่าแล้ว" : "จำลองการส่ง"}</span>}>
          <SwRow title="ส่งเข้า LINE" help="LINE เป็นช่องทางแจ้งเตือนเดียว ปิดแล้วจะไม่มีแจ้งเตือนเข้ามือถือ · ปิดต้องใส่ PIN" checked={n.line_enabled} disabled={!own} onChange={toggleLine} />
          {own && <div className="flex items-center gap-4 py-3 border-b border-line"><div className="flex-1"><b>ทดสอบส่ง</b><div className="text-[13px] text-muted">ส่งจริง 1 ข้อความ (นับโควตา) · ไม่มี token = จำลอง</div></div><button className="btn btn-sm" onClick={test}><Send size={14} />ทดสอบ LINE</button></div>}
          <div className="py-3"><QuotaBar used={n.line_quota.used} limit={n.line_quota.limit} />{n.line_quota.used >= n.line_quota.limit && <p className="text-sm text-red mt-2">โควตาเต็มแล้ว ระบบส่ง LINE ไม่ได้จนกว่าจะเริ่มเดือนใหม่</p>}</div>
          <Note>ตั้งค่า token ที่ไฟล์ env/api.env บนเครื่องแม่ข่าย (ไม่เก็บในฐานข้อมูล)</Note>
        </Card>
        <Card title="ส่งเมื่อไร (ตามเล่มบทที่ 1)">
          <div className="overflow-x-auto"><table className="tbl"><thead><tr><th>ระดับ</th><th>ไม่อยู่บ้าน</th><th>อยู่บ้าน</th></tr></thead><tbody>
            <tr><td>ปกติ (ส่งของ, เดินผ่าน)</td><td>บันทึกอย่างเดียว</td><td>บันทึกอย่างเดียว</td></tr>
            <tr><td>น่าสงสัย (วนเวียน, หมวก/ปิดหน้า)</td><td>LINE + ไฟ LED กล้อง</td><td>บันทึกอย่างเดียว</td></tr>
            <tr><td>ผู้บุกรุก (ปีน/ข้ามรั้ว)</td><td>LED ทันที → รอ VLM → LINE → ไซเรนหลัง 30 วิ</td><td>LINE อย่างเดียว (ไม่เปิด LED และไซเรน)</td></tr>
            <tr><td>ระบบขัดข้อง (กล้องหลุด/ถูกบัง, เครื่องแม่ข่ายกลับมา)</td><td>LINE</td><td>LINE</td></tr>
          </tbody></table></div>
        </Card>
        <Card title="ลดการแจ้งซ้ำ">
          <NumField label="เรื่องน่าสงสัยจากจุดเดิม ไม่ส่งซ้ำภายใน" unit="วินาที" value={d.cooldown_sec} min={0} max={3600} help="0 = ส่งทุกครั้ง · ผู้บุกรุกและระบบขัดข้องส่งเสมอ ไม่ถูกตัด" disabled={!own} onChange={(v) => setPd({ ...d, cooldown_sec: v })} />
          <SwRow title="ฉากทดสอบไม่ส่งออกนอกระบบ" help="เปิดตอนซ้อมนำเสนอ จะได้ไม่เปลืองโควตา LINE (ยังบันทึกในประวัติว่าข้ามการส่ง)" checked={d.quiet_test} disabled={!own} onChange={(v) => setPd({ ...d, quiet_test: v })} />
          {own && <SaveRow changed={JSON.stringify(d) !== JSON.stringify(prefs)} onReset={() => setPd(null)} onSave={() => api("/settings/notify_prefs", { method: "PUT", body: d }).then((r) => { setPrefs(r); setPd(null); toast({ app: "sys", title: "บันทึกค่าการแจ้งเตือนแล้ว" }); }).catch(showErr)} />}
        </Card>
        <Card title="เสียงเตือนบนเครื่องนี้" action={<span className="text-muted">ตั้งแยกแต่ละเครื่อง</span>}>
          <SwRow title="เปิดเสียงเมื่อมีแจ้งเตือนใหม่" help="เบราว์เซอร์ต้องเปิดหน้านี้ค้างไว้ และต้องเคยกดหน้าเว็บอย่างน้อยหนึ่งครั้ง" checked={sp.on} onChange={(v) => setSound("on", v)} />
          <SwRow title="ดังเฉพาะผู้บุกรุก" help="ไม่ดังกับเรื่องน่าสงสัยหรือระบบขัดข้อง" checked={sp.intruderOnly} onChange={(v) => setSound("intruderOnly", v)} />
          <div className="flex flex-wrap gap-2 pt-3"><select className="input w-56" value={sp.kind} aria-label="เสียง" onChange={(e) => { setSound("kind", e.target.value); setTimeout(() => playAlertSound("INTRUDER", true)); }}>{Object.entries(SOUNDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
            <button className="btn" onClick={() => playAlertSound("INTRUDER", true)}><Bell size={16} />ลองฟัง</button></div>
        </Card>
      </div>
    </div>
  );
}
