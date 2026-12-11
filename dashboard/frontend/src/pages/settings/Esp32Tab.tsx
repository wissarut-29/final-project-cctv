/* ตู้ควบคุม ESP32: สถานะสด (ทุก 5 วิ) · ไฟ 4 ดวงบนฝาตู้ · สั่งงานด้วยมือ (PIN) · ค่าการทำงาน · MQTT · คำสั่งล่าสุด */
import { useEffect, useState } from "react";
import { Eye, Siren, Upload, X } from "lucide-react";
import { api, API, ApiError } from "../../lib/api";
import { ACT_TH, SRC_TH2 } from "../../lib/labels";
import { clone } from "../../lib/store";
import { fDay, fT, fUptime, nowMs } from "../../lib/time";
import { useApp } from "../../state";
import { ControlBoxArt, SirenArt } from "../../components/art";
import { Card, Loading, Note, NumField, SaveRow } from "../../components/ui";

const LEDS: [string, string][] = [["GPIO16", "ไฟเลี้ยง"], ["GPIO17", "Wi-Fi"], ["GPIO18", "MQTT"], ["GPIO19", "ไซเรนทำงาน"]];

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
  const kv: [string, string, string?][] = [["การเชื่อมต่อ", e.online ? "ออนไลน์" : "ขาดการติดต่อ", e.online ? "text-acc" : "text-red"], ["ติดต่อล่าสุด", e.seen ? fT(e.seen) : "ยังไม่เคย"], ["สัญญาณ Wi-Fi", m.rssi != null ? `${m.rssi} dBm` : "–"], ["เฟิร์มแวร์", m.firmware || "–"], ["IP", m.ip || "–"], ["เปิดเครื่องมาแล้ว", fUptime(m.uptime_s)],
    ["เสียงไซเรนล่าสุด (ไมค์กล้อง)", !m.siren_sound ? "ยังไม่เคยตรวจ" : m.siren_sound.result === "ok" ? `ดังจริง ${Math.round(m.siren_sound.mean_db)} dB` : m.siren_sound.result === "quiet" ? `ไม่มีเสียง ${Math.round(m.siren_sound.mean_db)} dB` : "ตรวจไม่ได้", !m.siren_sound ? undefined : m.siren_sound.result === "ok" ? "text-acc" : m.siren_sound.result === "quiet" ? "text-red" : undefined],
    ["กระแสไซเรนล่าสุด (INA219)", m.ina === false ? "ยังไม่ได้ต่อ INA219" : !m.siren_current ? "ยังไม่เคยวัด" : m.siren_current.result === "ok" ? `ปกติ ${Math.round(m.siren_current.ma)} mA` : m.siren_current.result === "none" ? `ไม่มีกระแส ${Math.round(m.siren_current.ma)} mA` : m.siren_current.result === "over" ? `เกิน ${Math.round(m.siren_current.ma)} mA` : "วัดไม่ได้", !m.siren_current ? undefined : m.siren_current.result === "ok" ? "text-acc" : m.siren_current.result === "unknown" ? undefined : "text-red"]];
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
      {own && <FirmwareCard />}
      <Card title="การทำงานของตู้และ MQTT">
        <div className="grid gap-4 md:grid-cols-3">
          <NumField label="ไฟ LED กล้องดับเองหลังเปิด" unit="วินาที" value={d.spotlight_on_sec} min={10} max={1800} help="ใช้ทั้งตอนระบบสั่งและตอนกดเอง" disabled={!own} onChange={(v) => setD({ ...d, spotlight_on_sec: v })} />
          <NumField label="ทดสอบไซเรนนาน" unit="วินาที" value={d.siren_test_sec} min={1} max={10} help="สั้นพอไม่รบกวนบ้านข้างเคียง" disabled={!own} onChange={(v) => setD({ ...d, siren_test_sec: v })} />
          <label className="flex flex-col gap-1.5 md:col-span-3"><span className="label">ระดับเสียงไซเรนตู้ <b className="num">{d.siren_volume}</b> / 10</span>
            <input type="range" min={1} max={10} step={1} value={d.siren_volume} disabled={!own} className="w-full accent-[var(--acc)]" onChange={(ev) => setD({ ...d, siren_volume: Number(ev.target.value) })} />
            <span className="flex justify-between text-[12px] text-muted num"><span>1 เบาสุด</span><span>10 ดังเต็ม</span></span>
            <span className="text-[13px] text-muted">ใช้ทั้งตอนเกิดเหตุจริงและตอนกดทดสอบ · ต้องต่อ MOSFET ในตู้และใช้เฟิร์มแวร์ 1.5.0 ขึ้นไป ไม่อย่างนั้นดังเต็มเท่าเดิม</span>
            {d.siren_volume < 10 && <Note>ตั้งเบากว่า 10 อยู่ ไซเรนจะไล่ผู้บุกรุกและเรียกเพื่อนบ้านได้น้อยลง · อย่าลืมปรับกลับเป็น 10 หลังทดสอบ</Note>}</label>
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

/* อัปเดตเฟิร์มแวร์แบบดึง: อัปโหลด .bin → ตู้ดาวน์โหลดเองทาง HTTPS ตรวจ SHA-256 แล้วรีบูต (backend/app/firmware.py) */
const OTA_TH: Record<string, string> = { sent: "ส่งคำสั่งแล้ว รอตู้ตอบ", downloading: "ตู้กำลังดาวน์โหลด", ok: "ติดตั้งแล้ว ตู้กำลังรีบูต", done: "สำเร็จ ตู้ใช้รุ่นใหม่แล้ว", fail: "ไม่สำเร็จ", rejected: "ตู้ไม่รับคำสั่ง" };
const WHY_TH: Record<string, string> = { siren_on: "ไซเรนดังอยู่", busy: "ตู้กำลังอัปเดตอยู่", sha256: "ไฟล์ไม่ตรงกับที่อัปโหลด (SHA-256)", timeout: "ดาวน์โหลดค้าง", no_reply: "ตู้ไม่ตอบใน 60 วินาที", stale: "คำสั่งเก่าเกินไป", bad_size: "ไฟล์ใหญ่เกินช่องเฟิร์มแวร์", size_mismatch: "ขนาดไฟล์ไม่ตรง", disconnected: "การเชื่อมต่อหลุดระหว่างดาวน์โหลด" };

function FirmwareCard() {
  const { pin, toast } = useApp();
  const [f, setF] = useState<any>(null);
  const [file, setFile] = useState<File | null>(null);
  useEffect(() => { let on = true; const get = () => api("/esp32/firmware").then((r) => on && setF(r)).catch((e) => { if (e instanceof ApiError && e.status === 404) clearInterval(t); }); get(); const t = setInterval(() => !document.hidden && get(), 3000); return () => { on = false; clearInterval(t); }; }, []);
  if (!f) return null;
  const st = f.stored, j = f.job;
  const upload = () => file && pin("อัปโหลดเฟิร์มแวร์", `${file.name} · ${(file.size / 1024).toFixed(0)} KB · ยังไม่ส่งไปที่ตู้จนกว่าจะกดส่งอัปเดต`, async (p) => {
    const r = await fetch(API + "/esp32/firmware", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/octet-stream", "X-PIN": p }, body: file });
    const b = await r.json().catch(() => ({}));
    if (!r.ok) throw new ApiError(b?.error?.message || `อัปโหลดไม่สำเร็จ (${r.status})`, r.status, b?.error?.code);
    setF(b); setFile(null); toast({ app: "sys", title: `อัปโหลดเฟิร์มแวร์ ${b.stored.version} แล้ว` });
  });
  const install = () => pin("ส่งอัปเดตไปที่ตู้", `ตู้จะดาวน์โหลด ${st.version} แล้วรีบูต (ประมาณ 1 นาที) ระหว่างนั้นไซเรนใช้ไม่ได้ · ถ้ารุ่นใหม่ต่อระบบไม่ได้ใน 5 นาที ตู้ย้อนกลับรุ่นเดิมเอง`, async (p) => {
    setF(await api("/esp32/firmware/install", { method: "POST", body: { pin: p } })); toast({ app: "sys", title: "ส่งคำสั่งอัปเดตแล้ว" });
  });
  const busy = j && (j.state === "sent" || j.state === "downloading" || j.state === "ok");
  return (
    <Card title="อัปเดตเฟิร์มแวร์ตู้" action={<span className="text-muted">ตู้ดาวน์โหลดเอง ไม่ต้องอยู่วงเดียวกัน</span>}>
      <dl className="grid grid-cols-2 md:grid-cols-3 gap-3">
        <div className="rounded-2xl bg-canvas p-3"><dt className="text-[12px] text-muted">รุ่นในตู้ตอนนี้</dt><dd className="font-semibold num">{f.device_fw || "–"}</dd></div>
        <div className="rounded-2xl bg-canvas p-3"><dt className="text-[12px] text-muted">ไฟล์ที่อัปโหลดไว้</dt><dd className="font-semibold num">{st ? st.version : "ยังไม่มี"}</dd>{st && <div className="text-[12px] text-muted num">{(st.size / 1024).toFixed(0)} KB · {fDay(st.uploaded_at)} {fT(st.uploaded_at)} · SHA-256 {st.sha256.slice(0, 12)}…</div>}</div>
        {j && <div className={`rounded-2xl p-3 ${j.state === "fail" || j.state === "rejected" ? "bg-red-tint" : j.state === "done" ? "bg-canvas" : "bg-amber-tint"}`}><dt className="text-[12px] text-muted">อัปเดตล่าสุด → {j.version}</dt><dd className="font-semibold">{OTA_TH[j.state] || j.state}{j.state === "downloading" ? ` ${j.pct}%` : ""}</dd>{j.reason && <div className="text-[12px] text-muted">{WHY_TH[j.reason] || j.reason}</div>}</div>}
      </dl>
      <div className="flex flex-wrap items-center gap-2 mt-3">
        <input type="file" accept=".bin" className="text-sm" onChange={(ev) => setFile(ev.target.files?.[0] || null)} />
        <button className="btn" disabled={!file} onClick={upload}><Upload size={16} />อัปโหลด</button>
        <button className="btn btn-solid" disabled={!st || busy || !f.mqtt} onClick={() => install()}>ส่งอัปเดตไปที่ตู้</button>
      </div>
      <div className="mt-3"><Note>ไฟล์ .bin ได้จาก Arduino IDE เมนู Sketch → Export Compiled Binary (partition Minimal SPIFFS) · ต้องเป็นเฟิร์มแวร์ตู้ AI-IDS รุ่น 1.3.0 ขึ้นไป · ตู้ตรวจ SHA-256 ก่อนติดตั้ง ไฟล์เสียหรือถูกแก้จะไม่ถูกติดตั้ง{!f.mqtt && " · ตอนนี้ Backend ยังไม่ได้ต่อ MQTT จึงสั่งไม่ได้"}</Note></div>
    </Card>
  );
}
