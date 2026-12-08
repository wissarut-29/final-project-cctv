/* ตู้ควบคุม ESP32: สถานะสด (ทุก 5 วิ) · ไฟ 4 ดวงบนฝาตู้ · สั่งงานด้วยมือ (PIN) · ค่าการทำงาน · MQTT · คำสั่งล่าสุด */
import { useEffect, useState } from "react";
import { Eye, Siren, X } from "lucide-react";
import { api } from "../../lib/api";
import { ACT_TH, SRC_TH2 } from "../../lib/labels";
import { clone } from "../../lib/store";
import { fDay, fT, fUptime, nowMs } from "../../lib/time";
import { useApp } from "../../state";
import { ControlBoxArt, SirenArt } from "../../components/art";
import { Card, Loading, Note, NumField, SaveRow } from "../../components/ui";

const LEDS: [string, string][] = [["GPIO16", "ไฟเลี้ยง"], ["GPIO17", "Wi-Fi"], ["GPIO18", "MQTT"], ["GPIO32", "ไซเรนทำงาน"]];

export function Esp32Tab() {
  const { me, S, config, pin, toast, showErr } = useApp();
  const own = me?.role === "owner";
  const [e, setE] = useState<any>(null);
  const [d, setD] = useState<any>(null);
  useEffect(() => { let on = true; const get = () => api("/esp32").then((r) => { if (!on) return; setE(r); setD((x: any) => x ?? clone(r.config)); }).catch(() => {}); get(); const t = setInterval(() => !document.hidden && get(), 5000); return () => { on = false; clearInterval(t); }; }, []);
  if (!e || !d) return <Loading />;
  const m = e.metrics || {}, det = config!.detection;
  const sirenLeft = e.siren ? Math.max(0, Math.round((Date.parse(e.siren.ends_at) - nowMs()) / 1000)) : 0;
  const lightLeft = e.spotlight_until ? Math.max(0, Math.round((Date.parse(e.spotlight_until) - nowMs()) / 1000)) : 0;
  const changed = JSON.stringify(d) !== JSON.stringify(e.config);
  const cmd = (target: string) => {
    const go = async (p: string | null) => { setE(await api("/esp32/test", { method: "POST", body: { target, pin: p } })); toast({ app: "sys", title: ({ siren: "สั่งทดสอบไซเรนแล้ว", spotlight: "สั่งเปิดไฟ LED กล้องแล้ว", all_off: "สั่งดับทั้งหมดแล้ว" } as any)[target] }); };
    if (target === "all_off") go(null).catch(showErr);
    else pin(target === "siren" ? "ทดสอบไซเรน" : "เปิดไฟ LED กล้อง", target === "siren" ? `ไซเรนจะดัง ${d.siren_test_sec} วินาที เสียงดังถึงบ้านข้างเคียง` : `ไฟ LED กล้องจะเปิด ${d.spotlight_on_sec} วินาทีแล้วดับเอง`, go);
  };
  const kv: [string, string, string?][] = [["การเชื่อมต่อ", e.online ? "ออนไลน์" : "ขาดการติดต่อ", e.online ? "text-acc" : "text-red"], ["ติดต่อล่าสุด", e.seen ? fT(e.seen) : "ยังไม่เคย"], ["สัญญาณ Wi-Fi", m.rssi != null ? `${m.rssi} dBm` : "–"], ["เฟิร์มแวร์", m.firmware || "–"], ["IP", m.ip || "–"], ["เปิดเครื่องมาแล้ว", fUptime(m.uptime_s)]];
  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <Card title="ตู้ควบคุม" action={<span className="text-muted">อัปเดตทุก 5 วินาที</span>}>
          <div className="flex justify-center"><ControlBoxArt power={e.online} wifi={e.online} mqtt={e.online} siren={!!e.siren} size={170} /></div>
          <ul className="grid grid-cols-2 gap-2 mt-3">{LEDS.map(([pinNo, name], k) => { const on = k < 3 ? e.online : !!e.siren; return (
            <li key={pinNo} className="row-item"><span className={`size-2.5 rounded-full ${on ? (k === 3 ? "bg-red blink" : "bg-acc") : "bg-line"}`} /><span className="flex-1 text-sm">ไฟ{name}</span><span className="text-[12px] text-muted">{on ? (k === 3 ? "กะพริบ" : "ติด") : "ดับ"} · {pinNo}</span></li>); })}</ul>
        </Card>
        <div className="flex flex-col gap-4">
          <Card title="สถานะ"><dl className="grid grid-cols-2 md:grid-cols-3 gap-3">{kv.map(([k, v, c]) => <div key={k} className="rounded-2xl bg-canvas p-3"><dt className="text-[12px] text-muted">{k}</dt><dd className={`font-semibold num ${c || ""}`}>{v}</dd></div>)}</dl>
            <div className="grid grid-cols-2 gap-3 mt-3">
              <div className={`rounded-3xl p-4 flex items-center gap-3 ${e.siren ? "bg-red-tint" : "bg-canvas"}`}><SirenArt on={!!e.siren} size={56} /><div><b>ไซเรน</b><div className="text-[13px] text-muted">{e.siren ? `ดังอยู่ · ดับเองใน ${sirenLeft} วินาที${e.siren.test ? " (ทดสอบ)" : ""}` : "เงียบ"}</div></div></div>
              <div className={`rounded-3xl p-4 flex items-center gap-3 ${lightLeft ? "bg-amber-tint" : "bg-canvas"}`}><Eye size={28} /><div><b>ไฟ LED ในตัวกล้อง</b><div className="text-[13px] text-muted">{lightLeft ? `เปิดอยู่ · ดับเองใน ${lightLeft} วินาที` : "ปิด"} · สั่งผ่านเครือข่าย ไม่ผ่านตู้</div></div></div>
            </div>
            <div className="grid grid-cols-3 gap-3 mt-3 text-center">{[[e.today.siren, "ไซเรนดังวันนี้"], [e.today.light, "ไฟ LED กล้องเปิดวันนี้"], [e.offline_after_sec, "วินาทีที่เงียบแล้วถือว่าหลุด"]].map(([v, l]) => <div key={l} className="rounded-2xl bg-canvas p-3"><b className="tile-v">{v}</b><div className="text-[12px] text-muted">{l}</div></div>)}</div>
          </Card>
        </div>
      </div>
      {own && <Card title="สั่งงานด้วยมือ" action={<span className="text-muted">ไซเรนและไฟ LED กล้องต้องใส่ PIN</span>}>
        <div className="flex flex-wrap gap-2"><button className="btn" onClick={() => cmd("siren")}><Siren size={16} />ทดสอบไซเรน {d.siren_test_sec} วินาที</button><button className="btn" onClick={() => cmd("spotlight")}><Eye size={16} />เปิดไฟ LED กล้อง</button><button className="btn btn-solid" onClick={() => cmd("all_off")}><X size={16} />ดับทั้งหมด</button></div>
        <div className="mt-3"><Note>ปุ่มเปลี่ยนสถานะที่ระบบถือไว้ ตู้ควบคุมทำตามเมื่อเชื่อมต่อ · {S.demo ? "โหมดสาธิต: ไม่มีตู้จริง เห็นผลบนหน้าจอเท่านั้น" : "ถ้าตู้หลุด คำสั่งจะมีผลเมื่อกลับมาออนไลน์"}</Note></div>
      </Card>}
      <Card title="การทำงานของตู้และ MQTT">
        <div className="grid gap-4 md:grid-cols-3">
          <NumField label="ไฟ LED กล้องดับเองหลังเปิด" unit="วินาที" value={d.spotlight_on_sec} min={10} max={1800} help="ใช้ทั้งตอนระบบสั่งและตอนกดเอง" disabled={!own} onChange={(v) => setD({ ...d, spotlight_on_sec: v })} />
          <NumField label="ทดสอบไซเรนนาน" unit="วินาที" value={d.siren_test_sec} min={1} max={10} help="สั้นพอไม่รบกวนบ้านข้างเคียง" disabled={!own} onChange={(v) => setD({ ...d, siren_test_sec: v })} />
          <NumField label="ตู้ส่งสัญญาณชีพทุก" unit="วินาที" value={d.heartbeat_sec} min={2} max={60} help="ต้องสั้นกว่าเวลาที่ถือว่าหลุด" disabled={!own} onChange={(v) => setD({ ...d, heartbeat_sec: v })} />
          <label className="flex flex-col gap-1.5 md:col-span-2"><span className="label">MQTT Broker</span><input className="input" value={d.mqtt_broker} spellCheck={false} disabled={!own} onChange={(ev) => setD({ ...d, mqtt_broker: ev.target.value.trim() })} /><span className="text-[13px] text-muted">เช่น mqtt://192.168.1.2:1883 · ห้ามใส่รหัสผ่าน</span></label>
          <label className="flex flex-col gap-1.5"><span className="label">Topic</span><input className="input" value={d.mqtt_topic} spellCheck={false} disabled={!own} onChange={(ev) => setD({ ...d, mqtt_topic: ev.target.value.trim() })} /></label>
        </div>
        <p className="text-[13px] text-muted mt-3">ไซเรนดับเองเมื่อครบ <b>{det.siren_max_sec}</b> วินาที · หน่วงก่อนเปิดไซเรน <b>{det.siren_delay_sec}</b> วินาที (ยกเลิกได้ด้วย PIN) · แก้ได้ที่ <a href="#/settings/detection">การตรวจจับ</a></p>
        {own && <SaveRow changed={changed} onReset={() => setD(clone(e.config))} onSave={() => api("/settings/esp32", { method: "PUT", body: d }).then((r) => { setE(r); setD(clone(r.config)); toast({ app: "sys", title: "บันทึกค่าตู้ควบคุมแล้ว" }); }).catch(showErr)} />}
      </Card>
      <Card title="คำสั่งล่าสุด">
        {e.recent.length ? <ul className="flex flex-col gap-2">{e.recent.map((r: any, i: number) => (
          <li key={i} className="row-item"><span className={`size-2.5 rounded-full ${r.action === "siren_on" ? "bg-red" : r.action === "light_on" ? "bg-amber" : "bg-line"}`} />
            <span className="flex-1 text-sm">{ACT_TH[r.action] || r.action} · {SRC_TH2[r.source] || r.source}{r.incident_id && <> · <a href={`#/incidents/${r.incident_id}`}>เหตุ #{r.incident_id}</a></>}</span><time className="text-[12px] text-muted num">{fDay(r.at)} {fT(r.at)}</time></li>))}</ul>
          : <p className="text-muted">ยังไม่มีคำสั่ง</p>}
      </Card>
    </div>
  );
}
