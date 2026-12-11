/* เชื่อมกล้องจริงผ่าน go2rtc (11 ธ.ค. 2569) · ลำดับตามที่ผู้ใช้เลือก: ค้นหาอัตโนมัติ → ใส่ IP เอง → ผู้ดูแลตั้งสตรีมใน go2rtc
   รหัสกล้องส่งไป Backend ครั้งเดียวแล้วล้างทิ้ง · Backend เก็บไว้ใน go2rtc บนเครื่องแม่ข่ายเท่านั้น */
import { useEffect, useState } from "react";
import { Lock, Radar, RefreshCw } from "lucide-react";
import { api } from "../../lib/api";
import { useApp } from "../../state";
import { Note } from "../../components/ui";

type Found = { ip: string; xaddr: string; name?: string; hardware?: string; used_by?: { camera_id?: number; name?: string; stream?: string } | null };
type Tab = "auto" | "manual" | "stream";
const TABS: [Tab, string][] = [["auto", "ค้นหาอัตโนมัติ"], ["manual", "ใส่ IP เอง"], ["stream", "ผู้ดูแลตั้งใน go2rtc"]];

export function ConnectCamera({ target, setTarget }: { target: number | "new"; setTarget: (t: number | "new") => void }) {
  const { config, pin, toast, reloadConfig } = useApp();
  const [st, setSt] = useState<{ configured: boolean; streams: { name: string; online: boolean; host?: string }[] } | null>(null);
  const [tab, setTab] = useState<Tab>("auto");
  const [scan, setScan] = useState<{ busy: boolean; items?: Found[]; subnet?: string; took?: number; err?: string }>({ busy: false });
  const [sel, setSel] = useState<Found | null>(null);
  const [f, setF] = useState({ name: "", location: "", ip: "", port: 554, path: "stream1", profile: 0, username: "", password: "" });
  const loadStatus = () => api("/go2rtc/status").then(setSt).catch(() => setSt({ configured: false, streams: [] }));
  useEffect(() => { loadStatus(); }, []);
  const set = (k: string, v: any) => setF((x) => ({ ...x, [k]: v }));
  const isNew = target === "new";
  const tcam = isNew ? null : config!.cameras.find((c) => c.id === target);

  const doScan = async () => {
    setScan({ busy: true }); setSel(null);
    try { const r = await api("/cameras/discover", { method: "POST" }); setScan({ busy: false, items: r.items, subnet: r.subnet, took: r.took_ms }); if (r.items.length === 1) setSel(r.items[0]); }
    catch (e) { setScan({ busy: false, err: (e as Error).message }); }
  };
  const ip = tab === "auto" ? sel?.ip : f.ip.trim();
  const ready = !!ip && !!f.username && !!f.password && (!isNew || !!f.name.trim());
  const connect = () => {
    const body: any = { method: tab === "auto" ? "onvif" : "manual", camera_id: isNew ? null : target, name: f.name.trim(), location: f.location.trim() || null,
      ip, username: f.username, password: f.password, ...(tab === "auto" ? { xaddr: sel!.xaddr, profile: f.profile } : { port: f.port, path: f.path.trim() }) };
    pin(isNew ? "เพิ่มกล้อง" : "เปลี่ยนแหล่งภาพกล้อง", `ต่อกล้อง ${ip} แล้วลองดึงภาพ ใช้เวลาประมาณ 10 วินาที`, async (p) => {
      const r = await api("/cameras/connect", { method: "POST", body: { ...body, pin: p } });
      setF((x) => ({ ...x, password: "", name: "", location: "" })); await reloadConfig(); loadStatus(); setTarget(r.id);
      toast({ app: "sys", title: "เชื่อมกล้องแล้ว", body: `${r.name}${r.model ? ` (${r.model})` : ""} · ภาพสดผ่าน go2rtc` });
    });
  };

  if (st && !st.configured) return <section className="card p-5"><h2 className="text-[17px] font-semibold mb-2">เชื่อมกล้องจริง</h2><Note>ยังไม่ได้ติดตั้ง go2rtc บนเครื่องแม่ข่าย (ตั้ง GO2RTC_URL) จึงเชื่อมกล้องจริงไม่ได้</Note></section>;
  return (
    <section className="card p-5 flex flex-col gap-4" aria-label="เชื่อมกล้องจริง" id="connect-camera">
      <div className="flex flex-wrap items-center gap-2"><h2 className="text-[17px] font-semibold">เชื่อมกล้องจริง</h2>
        <div className="ml-auto flex rounded-full bg-canvas p-1" role="tablist">{TABS.map(([k, v]) => <button key={k} role="tab" aria-selected={tab === k} className={`rounded-full px-3 py-1.5 text-sm cursor-pointer ${tab === k ? "bg-solid text-solid-ink" : ""}`} onClick={() => setTab(k)}>{v}</button>)}</div></div>

      {tab !== "stream" && <div className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 sm:col-span-2"><span className="label">ใช้กับ</span>
          <select className="input" value={String(target)} onChange={(e) => setTarget(e.target.value === "new" ? "new" : +e.target.value)}>
            <option value="new">เพิ่มเป็นกล้องใหม่</option>{config!.cameras.map((c) => <option key={c.id} value={c.id}>แทนแหล่งภาพของ "{c.name}"</option>)}</select></label>
        {isNew ? <>
          <label className="flex flex-col gap-1.5"><span className="label">ชื่อกล้อง</span><input className="input" value={f.name} maxLength={64} placeholder="เช่น หน้าบ้าน" onChange={(e) => set("name", e.target.value)} /></label>
          <label className="flex flex-col gap-1.5"><span className="label">ตำแหน่ง</span><input className="input" value={f.location} maxLength={128} onChange={(e) => set("location", e.target.value)} /></label>
        </> : <p className="sm:col-span-2 text-[13px] text-muted">พื้นที่และค่าการวิเคราะห์ของ "{tcam?.name}" คงเดิม เปลี่ยนแค่แหล่งภาพ</p>}
      </div>}

      {tab === "auto" && <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3"><button className="btn" disabled={scan.busy} onClick={doScan}>{scan.busy ? <RefreshCw size={16} className="animate-spin" /> : <Radar size={16} />}{scan.busy ? "กำลังค้นหา…" : scan.items ? "ค้นหาอีกครั้ง" : "ค้นหากล้องในบ้าน"}</button>
          <span className="text-[13px] text-muted" role="status">{scan.busy ? "ถามทุกเครื่องในวงบ้าน ใช้เวลาประมาณ 10 วินาที" : scan.items ? `วง ${scan.subnet} · เจอ ${scan.items.length} ตัว ใน ${((scan.took || 0) / 1000).toFixed(1)} วินาที` : "กล้องต้องรองรับ ONVIF (Tapo: เปิด บัญชีกล้อง ในแอปก่อน)"}</span></div>
        {scan.err && <p className="text-sm text-red" role="alert">{scan.err}</p>}
        {scan.items && !scan.items.length && <Note>ไม่เจอกล้อง ONVIF ในวงนี้ · ตรวจว่ากล้องเปิดและต่อ Wi-Fi เดียวกับเครื่องแม่ข่าย หรือใช้แท็บ "ใส่ IP เอง"</Note>}
        {!!scan.items?.length && <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="กล้องที่เจอ">{scan.items.map((it) => (
          <button key={it.ip} role="radio" aria-checked={sel?.ip === it.ip} onClick={() => setSel(it)} className={`text-left rounded-3xl p-4 cursor-pointer border-2 ${sel?.ip === it.ip ? "border-acc bg-acc-tint" : "border-transparent bg-canvas"}`}>
            <b>{it.name || it.hardware || "กล้อง ONVIF"}</b><div className="text-[13px] text-muted">IP {it.ip}{it.used_by ? ` · ใช้อยู่กับ ${it.used_by.name || `สตรีม ${it.used_by.stream}`}` : " · ยังไม่ได้ใช้"}</div></button>))}</div>}
        {sel && <label className="flex flex-col gap-1.5 max-w-sm"><span className="label">ความละเอียด</span><select className="input" value={f.profile} onChange={(e) => set("profile", +e.target.value)}><option value={0}>ภาพชัด (สตรีมหลัก · แนะนำ)</option><option value={1}>ภาพเล็ก (สตรีมย่อย · ประหยัดเน็ต)</option></select></label>}
      </div>}

      {tab === "manual" && <div className="grid gap-3 sm:grid-cols-3">
        <label className="flex flex-col gap-1.5"><span className="label">IP กล้อง</span><input className="input" value={f.ip} inputMode="decimal" spellCheck={false} placeholder="192.168.1.20" onChange={(e) => set("ip", e.target.value)} /></label>
        <label className="flex flex-col gap-1.5"><span className="label">พอร์ต RTSP</span><input className="input" type="number" min={1} max={65535} value={f.port} onChange={(e) => set("port", +e.target.value || 554)} /></label>
        <label className="flex flex-col gap-1.5"><span className="label">ที่อยู่สตรีม</span><input className="input" value={f.path} spellCheck={false} onChange={(e) => set("path", e.target.value)} /></label>
        <p className="sm:col-span-3 text-[13px] text-muted">Tapo: stream1 = ภาพชัด, stream2 = ภาพเล็ก · ยี่ห้ออื่นดูคู่มือกล้อง</p>
      </div>}

      {tab !== "stream" && (tab === "manual" || sel) && <div className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5"><span className="label">ชื่อผู้ใช้กล้อง</span><input className="input" value={f.username} autoComplete="off" spellCheck={false} onChange={(e) => set("username", e.target.value)} /></label>
        <label className="flex flex-col gap-1.5"><span className="label">รหัสผ่านกล้อง</span><input className="input" type="password" value={f.password} autoComplete="new-password" onChange={(e) => set("password", e.target.value)} /></label>
        <div className="sm:col-span-2 flex flex-wrap items-center gap-3"><button className="btn btn-solid" disabled={!ready} onClick={connect}><Lock size={16} />เชื่อมต่อ (ใส่ PIN)</button>
          <span className="text-[13px] text-muted">รหัสกล้องเก็บใน go2rtc บนเครื่องแม่ข่ายเท่านั้น ไม่เก็บในฐานข้อมูลและไม่แสดงกลับในหน้านี้</span></div>
      </div>}

      {tab === "stream" && <div className="flex flex-col gap-3">
        <Note>สำหรับผู้ดูแลระบบ: เพิ่มกล้องในไฟล์ go2rtc.yaml บนเครื่องแม่ข่าย (หัวข้อ streams) แล้วรีสตาร์ท go2rtc จากนั้นที่การ์ดกล้องด้านล่าง เลือกแหล่งภาพ "สตรีมจาก go2rtc" แล้วเลือกชื่อสตรีม</Note>
        <div className="flex flex-wrap gap-2">{st?.streams.length ? st.streams.map((s) => <span key={s.name} className={`chip ${s.online ? "bg-acc-tint text-acc" : "bg-grey-tint text-grey"}`}>{s.name}{s.host ? ` · ${s.host}` : ""}{s.online ? "" : " · ยังไม่ได้ต่อ"}</span>) : <span className="text-[13px] text-muted">ยังไม่มีสตรีมใน go2rtc</span>}
          <button className="btn btn-sm" onClick={loadStatus}><RefreshCw size={14} />โหลดใหม่</button></div>
      </div>}
    </section>
  );
}

export const useGo2rtcStreams = () => {
  const [s, setS] = useState<string[]>([]);
  useEffect(() => { api("/go2rtc/status").then((r) => setS((r.streams || []).map((x: any) => x.name))).catch(() => setS([])); }, []);
  return s;
};
