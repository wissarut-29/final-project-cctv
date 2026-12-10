/* ตั้งค่ากล้อง: แก้ทุกตัวในร่างเดียว บันทึกด้วยปุ่มเดียว · ปิดกล้อง = ลดการป้องกัน ต้องใส่ PIN · ลบกล้องต้องใส่ PIN */
import { useEffect, useState } from "react";
import { FlaskConical, Link2, Lock, Plus, Trash2, Video } from "lucide-react";
import { api } from "../../lib/api";
import { SRC_TYPE } from "../../lib/labels";
import { clone } from "../../lib/store";
import { useApp } from "../../state";
import { CameraFeed, urlKind } from "../../components/CameraFeed";
import { Note, NumField, Switch } from "../../components/ui";
import { ConnectCamera, useGo2rtcStreams } from "./ConnectCamera";
import { API } from "../../lib/api";

const SRC_HELP: Record<string, string> = {
  demo: "ภาพจำลองในเบราว์เซอร์ ไม่ต้องตั้งค่าเพิ่ม", sample: "เลือกไฟล์วิดีโอหรือภาพที่วางไว้ในโฟลเดอร์ web/samples",
  url: "ลิงก์ภาพนิ่ง, MJPEG, วิดีโอ .mp4/.webm หรือสตรีม HLS .m3u8 · ระบบดูชนิดเอง", go2rtc: "ภาพสดจากกล้องจริงผ่าน go2rtc · ใช้ปุ่ม เชื่อมกล้องจริง ด้านบน หรือเลือกชื่อสตรีมที่ผู้ดูแลตั้งไว้",
};
const pick = (c: any) => ({ id: c.id, key: c.key, name: c.name, location: c.location || "", source_type: c.source_type, source_ref: c.source_ref || "", enabled: c.enabled, is_demo: c.is_demo, zones: c.zones || [], opts: { ...c.opts } });
const payload = (d: any) => ({ id: d.id, name: d.name.trim(), location: d.location.trim() || null, source_type: d.source_type, source_ref: d.source_ref.trim() || null, enabled: d.enabled, opts: d.opts });
const IMG_RE = /\.(jpe?g|png|webp|gif)(\?|#|$)/i;

function testSource(d: any): Promise<{ ok: boolean; msg: string }> {
  const url = d.source_type === "sample" ? `samples/${encodeURIComponent(d.source_ref)}` : d.source_type === "go2rtc" ? `${API}/go2rtc/frame.jpeg?src=${encodeURIComponent(d.source_ref)}&_t=${Date.now()}` : d.source_ref, t0 = performance.now();
  if (!d.source_ref) return Promise.resolve({ ok: false, msg: "ยังไม่ได้ใส่แหล่งภาพ" });
  if (d.source_type === "go2rtc" && d.id == null) return Promise.resolve({ ok: false, msg: "บันทึกกล้องก่อนแล้วค่อยทดสอบ" });
  const k = d.source_type === "sample" ? (IMG_RE.test(d.source_ref) ? "image" : "video") : d.source_type === "go2rtc" ? "image" : urlKind(d.source_ref);
  const ms = () => Math.round(performance.now() - t0);
  const img = () => new Promise<any>((ok) => { const el = new Image(); el.onload = () => ok({ ok: true, msg: `ได้ภาพนิ่ง ${el.naturalWidth}×${el.naturalHeight} ใน ${ms()} มิลลิวินาที` }); el.onerror = () => ok(null); el.src = url; });
  const vid = () => new Promise<any>((ok) => { const v = document.createElement("video"); v.muted = true; v.preload = "metadata"; v.onloadedmetadata = () => ok({ ok: true, msg: `ได้วิดีโอ ${v.videoWidth}×${v.videoHeight} ใน ${ms()} มิลลิวินาที` }); v.onerror = () => ok(null); v.src = url; });
  const run = async () => k === "hls" ? { ok: true, msg: "สตรีม HLS: ดูผลที่ภาพตัวอย่างด้านซ้าย (เซิร์ฟเวอร์ต้องอนุญาต CORS)" }
    : k === "video" ? (await vid()) || { ok: false, msg: "เล่นวิดีโอไม่ได้ ตรวจ URL หรือชนิดไฟล์ (.mp4/.webm)" }
    : (await img()) || (k === "unknown" && (await vid())) || { ok: false, msg: d.source_type === "go2rtc" ? "go2rtc ดึงภาพจากกล้องไม่ได้ ตรวจว่ากล้องออนไลน์ หรือบันทึกการแก้ก่อน" : "เปิดไม่ได้ทั้งแบบภาพและวิดีโอ ตรวจ URL หรือเครือข่าย" };
  return Promise.race([run(), new Promise<any>((ok) => setTimeout(() => ok({ ok: false, msg: "หมดเวลา 15 วินาที ยังไม่ได้ภาพ" }), 15000))]);
}

export function CamerasTab() {
  const { config, me, S, pin, toast, showErr, reloadConfig } = useApp();
  const own = me?.role === "owner";
  const [draft, setDraft] = useState<any[]>(() => config!.cameras.map(pick));
  const [tests, setTests] = useState<Record<string, any>>({});
  const [samples, setSamples] = useState<string[] | null>(null);
  const [target, setTarget] = useState<number | "new">("new");
  const g2s = useGo2rtcStreams();
  const connectTo = (id: number) => { setTarget(id); document.getElementById("connect-camera")?.scrollIntoView({ behavior: "smooth", block: "start" }); };
  useEffect(() => { setDraft(config!.cameras.map(pick)); }, [config]);
  useEffect(() => { if (own) api("/config/samples").then((r) => setSamples(r.items || [])).catch(() => setSamples([])); }, [own]);
  const orig = Object.fromEntries(config!.cameras.map((c) => [c.id, JSON.stringify(payload(pick(c)))]));
  const changed = draft.filter((d) => d.id == null || orig[d.id] !== JSON.stringify(payload(d)));
  const off = changed.some((d) => d.id != null && config!.cameras.find((c) => c.id === d.id)?.enabled && !d.enabled);
  const set = (k: string, f: string, v: any) => setDraft((ds) => ds.map((d) => (String(d.id ?? d.key) === k ? (f.startsWith("opts.") ? { ...d, opts: { ...d.opts, [f.slice(5)]: v } } : { ...d, [f]: v, ...(f === "source_type" ? { source_ref: "" } : {}) }) : d)));
  const saveAll = () => {
    if (changed.some((d) => !d.name.trim())) return toast({ app: "sys", title: "บันทึกไม่ได้", body: "ทุกกล้องต้องมีชื่อ" });
    const go = async (p: string | null) => { await api("/cameras", { method: "PUT", body: { cameras: changed.map(payload), pin: p } }); await reloadConfig(); toast({ app: "sys", title: "บันทึกกล้องแล้ว" }); };
    off ? pin("บันทึกกล้อง", "มีการปิดกล้อง ถือเป็นการลดการป้องกัน ต้องใส่ PIN", go) : go(null).catch(showErr);
  };
  const del = (d: any) => {
    if (d.id == null) return setDraft((ds) => ds.filter((x) => x !== d));
    pin("ลบกล้อง", `ลบ "${d.name}" และพื้นที่ทั้งหมดของกล้องนี้ทันที ย้อนกลับไม่ได้`, async (p) => { await api(`/cameras/${d.id}`, { method: "DELETE", body: { pin: p } }); await reloadConfig(); toast({ app: "sys", title: "ลบกล้องแล้ว", body: d.name }); });
  };
  const add = () => setDraft((ds) => [...ds, { id: null, key: `new${Date.now()}`, name: `กล้องใหม่ ${ds.filter((d) => d.id == null).length + 1}`, location: "", source_type: "url", source_ref: "", enabled: true, is_demo: false, zones: [], opts: { infer_fps: 5, infer_size: 640, stale_sec: 30, refresh_sec: 2 } }]);
  return (
    <div className="flex flex-col gap-4">
      {own && <ConnectCamera target={target} setTarget={setTarget} />}
      {draft.map((d) => { const k = String(d.id ?? d.key), t = tests[k], o = d.opts, dis = !own;
        const st = d.id == null ? ["bg-grey-tint text-grey", "ยังไม่ได้บันทึก"] : !d.enabled ? ["bg-grey-tint text-grey", "ปิดใช้งาน"] : S?.cameras_online?.[d.key] ? ["bg-acc-tint text-acc", "ออนไลน์"] : ["bg-red-tint text-red", "ขาดการติดต่อ"];
        return (
          <section key={k} className="card p-5" aria-label={d.name || "กล้องใหม่"}>
            <div className="flex flex-wrap items-center gap-2 mb-4"><h2 className="text-[17px] font-semibold">{d.name || "กล้องใหม่"}</h2>
              {d.is_demo && <span className="chip bg-grey-tint text-grey"><FlaskConical size={13} />กล้องสาธิต</span>}<span className={`chip ${st[0]}`}>{st[1]}</span>
              {own && d.id != null && <button className="btn btn-sm ml-auto" onClick={() => connectTo(d.id)}><Link2 size={14} />เชื่อมกล้องจริง</button>}
              {own && <button className={`btn btn-sm btn-danger ${d.id == null ? "ml-auto" : ""}`} onClick={() => del(d)}><Trash2 size={14} />ลบกล้อง</button>}</div>
            <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
              <div className="flex flex-col gap-2">
                <CameraFeed cam={d} o={{ rounded: "rounded-3xl" }} />
                <div className="flex flex-wrap items-center gap-2"><button className="btn btn-sm" disabled={d.source_type === "demo"} onClick={async () => { setTests((x) => ({ ...x, [k]: { ok: null, msg: "กำลังทดสอบ…" } })); const r = await testSource(d); setTests((x) => ({ ...x, [k]: r })); }}><Video size={14} />ทดสอบภาพ</button>
                  <span className={`text-[13px] ${t?.ok ? "text-acc" : t?.ok === false ? "text-red" : "text-muted"}`} role="status">{t ? t.msg : d.source_type === "demo" ? "ภาพจำลองไม่ต้องทดสอบ" : ""}</span></div>
                {d.id != null && <span className="text-[12px] text-muted">รหัสสตรีม cam:{d.key}</span>}
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="flex flex-col gap-1.5"><span className="label">ชื่อกล้อง</span><input className="input" value={d.name} maxLength={64} disabled={dis} onChange={(e) => set(k, "name", e.target.value)} /></label>
                <label className="flex flex-col gap-1.5"><span className="label">ตำแหน่ง</span><input className="input" value={d.location} maxLength={128} disabled={dis} onChange={(e) => set(k, "location", e.target.value)} /></label>
                <label className="flex flex-col gap-1.5 sm:col-span-2"><span className="label">แหล่งภาพ</span><select className="input" value={d.source_type} disabled={dis} onChange={(e) => set(k, "source_type", e.target.value)}>{Object.entries(SRC_TYPE).map(([kk, v]) => <option key={kk} value={kk}>{v}</option>)}</select><span className="text-[13px] text-muted">{SRC_HELP[d.source_type]}</span></label>
                {d.source_type === "sample" && (samples?.length ? <label className="flex flex-col gap-1.5 sm:col-span-2"><span className="label">ไฟล์ใน web/samples</span><select className="input" value={d.source_ref} disabled={dis} onChange={(e) => set(k, "source_ref", e.target.value)}><option value="">— เลือกไฟล์ —</option>{samples.map((f) => <option key={f} value={f}>{f}</option>)}</select></label>
                  : <label className="flex flex-col gap-1.5 sm:col-span-2"><span className="label">ไฟล์ใน web/samples</span><input className="input" value={d.source_ref} placeholder="เช่น front.mp4" disabled={dis} onChange={(e) => set(k, "source_ref", e.target.value)} /><span className="text-[13px] text-muted">{samples ? "ยังไม่มีไฟล์ในโฟลเดอร์ web/samples" : "กำลังโหลดรายชื่อไฟล์…"}</span></label>)}
                {(d.source_type === "url" || d.source_type === "go2rtc") && <label className="flex flex-col gap-1.5 sm:col-span-2"><span className="label">{d.source_type === "url" ? "URL" : "ชื่อสตรีม"}</span>
                  <input className="input" value={d.source_ref} disabled={dis} spellCheck={false} list={d.source_type === "go2rtc" ? "g2-streams" : undefined} placeholder={d.source_type === "url" ? "http://192.168.1.20/snapshot.jpg หรือ …/live.m3u8" : "front"} maxLength={d.source_type === "url" ? 512 : 128} onChange={(e) => set(k, "source_ref", e.target.value)} />
                  {d.source_type === "url" && <span className="text-[13px] text-muted">{d.source_ref && <>ตรวจพบ: <b>{{ hls: "สตรีม HLS", video: "วิดีโอ", image: "ภาพ", unknown: "ไม่ทราบชนิด (ลองเป็นภาพก่อน แล้วลองเป็นวิดีโอ)" }[urlKind(d.source_ref)]}</b> · </>}ห้ามใส่รหัสผ่านใน URL · ถ้าเปิดแดชบอร์ดผ่าน https เบราว์เซอร์จะบล็อกลิงก์ http</span>}</label>}
                <fieldset className="sm:col-span-2 rounded-3xl bg-canvas p-4 grid gap-3 sm:grid-cols-2"><legend className="px-2 text-sm font-semibold">การวิเคราะห์ภาพ</legend>
                  <NumField label="เฟรมเข้าโมเดล" unit="ต่อวินาที" value={o.infer_fps} min={1} max={30} disabled={dis} onChange={(v) => set(k, "opts.infer_fps", v)} />
                  <label className="flex flex-col gap-1.5"><span className="label">ขนาดภาพเข้าโมเดล</span><select className="input" value={o.infer_size} disabled={dis} onChange={(e) => set(k, "opts.infer_size", +e.target.value)}>{[640, 960, 1280].map((s) => <option key={s} value={s}>{s} px{s === 640 ? " (เร็ว)" : s === 1280 ? " (เห็นไกล)" : ""}</option>)}</select></label>
                  <NumField label="ถือว่าภาพขาดเมื่อเงียบ" unit="วินาที" value={o.stale_sec} min={10} max={300} disabled={dis} onChange={(v) => set(k, "opts.stale_sec", v)} />
                  {d.source_type === "url" && <NumField label="ภาพนิ่งดึงใหม่ทุก" unit="วินาที" value={o.refresh_sec} min={1} max={60} disabled={dis} onChange={(v) => set(k, "opts.refresh_sec", v)} />}
                </fieldset>
                <div className="sm:col-span-2 flex items-center gap-4"><div className="flex-1"><b>เปิดใช้กล้องนี้</b><div className="text-[13px] text-muted">ปิดกล้องถือเป็นการลดการป้องกัน ตอนบันทึกต้องใส่ PIN</div></div><Switch checked={d.enabled} disabled={dis} label={`เปิดใช้กล้อง ${d.name}`} onChange={(v) => set(k, "enabled", v)} /></div>
              </div>
            </div>
          </section>);
      })}
      {own && <>
        <button className="btn self-start" onClick={add}><Plus size={16} />เพิ่มกล้อง</button>
        <datalist id="g2-streams">{g2s.map((n) => <option key={n} value={n} />)}</datalist>
        <Note>ฐานข้อมูลไม่เก็บรหัสผ่านกล้อง · กล้องจริงต่อผ่าน go2rtc บนเครื่องแม่ข่าย (ใช้ "เชื่อมกล้องจริง" ด้านบน)</Note>
        <div className="sticky bottom-24 lg:bottom-4 z-20 card bg-canvas shadow-xl p-3 flex flex-wrap items-center gap-3">
          <span className="text-sm" role="status">{changed.length ? <><b>แก้ไขแล้ว {changed.length} กล้อง</b> ยังไม่ได้บันทึก{off ? " · มีการปิดกล้อง ต้องใส่ PIN" : ""}</> : <span className="text-muted">บันทึกครบแล้ว · ตัวตรวจจับใช้ฉบับที่ {config!.version}</span>}</span>
          <div className="ml-auto flex gap-2"><button className="btn" disabled={!changed.length} onClick={() => setDraft(clone(config!.cameras).map(pick))}>ยกเลิกการแก้</button><button className="btn btn-solid" disabled={!changed.length} onClick={saveAll}>{off && <Lock size={16} />}บันทึก{off ? " (ใส่ PIN)" : ""}</button></div>
        </div>
      </>}
    </div>
  );
}
