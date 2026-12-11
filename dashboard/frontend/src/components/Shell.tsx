import { useEffect, useRef, useState, type ReactNode } from "react";
import { BarChart3, Bell, FileText, FlaskConical, HeartPulse, KeyRound, LayoutDashboard, Lock, LogOut, Moon, Settings, ShieldAlert, ShieldCheck, ShieldOff, ShieldX, Siren, Sun, Timer, Video, WifiOff, MessageSquare, MoreHorizontal } from "lucide-react";
import { api } from "../lib/api";
import { APP, MODES, STATUS, VLM_STATE, title } from "../lib/labels";
import { fHM, fLong, fT, fWhen, mmss, nowMs, secsLeft } from "../lib/time";
import { useApp } from "../state";
import { LevelChip, Modal } from "./ui";

export const NAV: [string, string, typeof LayoutDashboard][] = [
  ["#/", "แดชบอร์ด", LayoutDashboard], ["#/cameras", "กล้อง", Video], ["#/incidents", "เหตุการณ์", Siren], ["#/summary", "สรุปผล", BarChart3],
  ["#/reports", "รายงาน", FileText], ["#/health", "สุขภาพระบบ", HeartPulse], ["#/settings/zones", "ตั้งค่า", Settings],
];
const TITLES: Record<string, [string, string]> = {
  "": ["แดชบอร์ด", "ภาพรวมการเฝ้าระวังและอุปกรณ์รอบบ้าน"], cameras: ["กล้อง", "เลือกกล้องและรูปแบบการแสดงภาพ"], incidents: ["เหตุการณ์", "ตรวจสอบหลักฐานและจัดการเหตุการณ์"],
  summary: ["สรุปผล", "ดูแนวโน้มและสถิติการตรวจจับ"], reports: ["รายงาน", "ตัวชี้วัดผลการทำงานเทียบกับเกณฑ์ในเล่ม"], health: ["สุขภาพระบบ", "ตรวจการเชื่อมต่อของแต่ละส่วน"], settings: ["ตั้งค่า", "จัดการอุปกรณ์และการเฝ้าระวัง"],
};

function StatusBand() {
  const { S, unknown, me, pin, setS, toast } = useApp();
  if (!S) return null;
  const base = "flex flex-wrap items-center gap-3 rounded-[24px] px-5 py-3";
  if (unknown) return <div className={`${base} bg-grey-tint`} role="status"><WifiOff size={20} /><div><b>ไม่ทราบสถานะ</b><div className="text-[13px] text-muted">หน้าจอไม่ได้อัปเดตล่าสุด กำลังเชื่อมต่อใหม่ ห้ามถือว่าระบบปกติ</div></div></div>;
  if (S.siren) return (
    <div className={`${base} bg-red text-white`} role="alert"><Siren size={22} className="blink" />
      <div className="flex-1"><b>ไซเรนกำลังดัง · เหตุการณ์ #{S.siren.incident_id}</b><div className="text-[13px] opacity-90">ไซเรนจะดับเองเมื่อครบเวลา หรือปิดด้วย PIN</div></div>
      <span className="num">ดับเองใน <b>{mmss(secsLeft(S.siren.ends_at))}</b></span>
      {S.siren.incident_id && <a className="underline font-semibold" href={`#/incidents/${S.siren.incident_id}`}>ดูเหตุการณ์</a>}
    </div>
  );
  const p = S.pending;
  if (p?.siren_deadline) return (
    <div className={`${base} bg-amber-tint`} role="alert"><Timer size={22} className="text-amber" />
      <div className="flex-1 min-w-[220px]"><b>ตรวจพบผู้บุกรุก · ไซเรนจะดังใน <span className="text-[28px] align-middle num text-amber">{mmss(secsLeft(p.siren_deadline))}</span></b>
        <div className="text-[13px] text-muted">{VLM_STATE[p.vlm_state] || ""} · ไฟ LED กล้องเปิดแล้ว{p.incident_id && <> · <a className="underline" href={`#/incidents/${p.incident_id}`}>ดูเหตุการณ์</a></>}</div></div>
      {me?.role !== "viewer" && <button className="btn btn-solid" onClick={() => pin("ยกเลิกไซเรน", "ไซเรนภายนอกจะไม่ดังสำหรับเหตุนี้ ระบบยังบันทึกและแจ้ง LINE ตามปกติ",
        async (pinv) => { setS(await api("/alarm/cancel", { method: "POST", body: { pin: pinv } })); toast({ app: "sys", title: "ยกเลิกไซเรนแล้ว" }); })}><Lock size={16} />ยกเลิกไซเรน (ใส่ PIN)</button>}
    </div>
  );
  const st = STATUS[S.status] || STATUS.unknown, Ic = { off: ShieldOff, armed: ShieldCheck, partial: ShieldAlert, down: ShieldX }[S.status as "off"] || ShieldAlert;
  const tone = st.tone === "acc" ? "bg-acc-tint text-acc" : st.tone === "amber" ? "bg-amber-tint text-amber" : st.tone === "red" ? "bg-red-tint text-red" : "bg-canvas";
  return (
    <div className={`${base} ${tone}`} role="status"><Ic size={22} />
      <div className="flex-1 min-w-[200px]"><b>{st.title}{S.status !== "off" && ` · โหมด${MODES[S.mode]?.th}`}</b><div className="text-[13px] text-ink/70">{S.reason}</div></div>
      <span className="text-[13px] text-ink/70 num">อัปเดต {fT(S.server_time)}{S.next_change && ` · ตามตาราง ${fHM(S.next_change.at)} เปลี่ยนเป็น${MODES[S.next_change.mode]?.th}`}</span>
    </div>
  );
}

function PasswordDialog({ onClose }: { onClose: () => void }) {
  const { toast } = useApp(); const [msg, setMsg] = useState("");
  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault(); const f = new FormData(e.currentTarget);
    if (f.get("n1") !== f.get("n2")) return setMsg("รหัสผ่านใหม่ทั้งสองช่องไม่ตรงกัน");
    try { await api("/auth/password", { method: "POST", body: { current: f.get("cur"), new: f.get("n1") } }); onClose(); toast({ app: "sys", title: "เปลี่ยนรหัสผ่านแล้ว", body: "เครื่องอื่นถูกออกจากระบบแล้ว" }); }
    catch (er) { setMsg((er as Error).message); }
  };
  return (
    <Modal title="เปลี่ยนรหัสผ่าน" onClose={onClose}>
      <form className="flex flex-col gap-3" onSubmit={submit}>
        <label className="flex flex-col gap-1"><span className="label">รหัสผ่านเดิม</span><input name="cur" className="input" type="password" autoComplete="current-password" required autoFocus /></label>
        <label className="flex flex-col gap-1"><span className="label">รหัสผ่านใหม่ (อย่างน้อย 10 ตัว)</span><input name="n1" className="input" type="password" minLength={10} autoComplete="new-password" required /></label>
        <label className="flex flex-col gap-1"><span className="label">ยืนยันรหัสผ่านใหม่</span><input name="n2" className="input" type="password" minLength={10} autoComplete="new-password" required /></label>
        <p className="text-sm text-red min-h-5" role="alert">{msg}</p>
        <p className="text-[13px] text-muted">เปลี่ยนแล้ว เครื่องอื่นที่ล็อกอินบัญชีนี้อยู่จะถูกออกจากระบบ</p>
        <div className="flex gap-2"><button type="button" className="btn flex-1" onClick={onClose}>ยกเลิก</button><button className="btn btn-solid flex-1">เปลี่ยนรหัสผ่าน</button></div>
      </form>
    </Modal>
  );
}
function PinChangeDialog({ onClose }: { onClose: () => void }) {
  /* ลืม PIN (ผู้ใช้สั่ง 11 ธ.ค. 69): ตั้ง PIN ใหม่ด้วยรหัสผ่านเข้าระบบแทน PIN เดิม */
  const { toast } = useApp(); const [msg, setMsg] = useState(""); const [forgot, setForgot] = useState(false);
  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault(); const f = new FormData(e.currentTarget);
    if (f.get("n1") !== f.get("n2")) return setMsg("PIN ใหม่ทั้งสองช่องไม่ตรงกัน");
    const body = forgot ? { password: f.get("pw"), new: f.get("n1") } : { current: f.get("cur"), new: f.get("n1") };
    try { await api("/auth/pin", { method: "POST", body }); onClose(); toast({ app: "sys", title: forgot ? "ตั้ง PIN ใหม่แล้ว" : "เปลี่ยน PIN แล้ว", body: "ครั้งถัดไปให้ใช้ PIN ใหม่" }); }
    catch (er) { setMsg((er as Error).message); }
  };
  const pinIn = (name: string, label: string, ac: string) => <label className="flex flex-col gap-1"><span className="label">{label}</span><input name={name} className="input num" type="password" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete={ac} required /></label>;
  return (
    <Modal title={forgot ? "ลืม PIN · ตั้งใหม่" : "เปลี่ยน PIN"} onClose={onClose}>
      <form className="flex flex-col gap-3" onSubmit={submit}>
        {forgot
          ? <label className="flex flex-col gap-1"><span className="label">รหัสผ่านเข้าระบบ</span><input name="pw" className="input" type="password" autoComplete="current-password" required /></label>
          : pinIn("cur", "PIN เดิม", "current-password")}
        <button type="button" className="self-start text-[13px] underline text-muted cursor-pointer" onClick={() => { setForgot(!forgot); setMsg(""); }}>
          {forgot ? "จำ PIN เดิมได้" : "ลืม PIN? ใช้รหัสผ่านเข้าระบบแทน"}</button>
        {pinIn("n1", "PIN ใหม่ (ตัวเลข 6 หลัก)", "new-password")}{pinIn("n2", "ยืนยัน PIN ใหม่", "new-password")}
        <p className="text-sm text-red min-h-5" role="alert">{msg}</p>
        <p className="text-[13px] text-muted">PIN ใช้ยืนยันก่อนเปลี่ยนเป็นโหมดอยู่บ้าน ยกเลิกหรือปิดไซเรน และแก้ค่าที่ลดการป้องกัน · ห้ามเลขเรียงหรือเลขซ้ำ · ใส่ผิด 5 ครั้งจะล็อก 15 นาที</p>
        <div className="flex gap-2"><button type="button" className="btn flex-1" onClick={onClose}>ยกเลิก</button><button className="btn btn-solid flex-1">{forgot ? "ตั้ง PIN ใหม่" : "เปลี่ยน PIN"}</button></div>
      </form>
    </Modal>
  );
}

function UserMenu({ up }: { up?: boolean }) {
  const { me, logout } = useApp(); const [open, setOpen] = useState(false); const [dlg, setDlg] = useState<"pw" | "pin" | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { const c = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); }; addEventListener("mousedown", c); return () => removeEventListener("mousedown", c); }, []);
  if (!me) return null;
  const R = { owner: "เจ้าของบ้าน", member: "สมาชิก", viewer: "ผู้ชม" }[me.role];
  return (
    <div className="relative" ref={ref}>
      <button className="size-11 rounded-full bg-solid text-solid-ink font-semibold cursor-pointer" aria-label={`บัญชี ${me.display_name}`} aria-expanded={open} onClick={() => setOpen(!open)}>{me.display_name.slice(0, 1)}</button>
      {open && (
        <div role="menu" className={`absolute z-40 w-60 rounded-3xl bg-canvas p-2 shadow-xl border border-line ${up ? "bottom-14 left-0" : "top-14 right-0"}`}>
          <div className="px-3 py-2"><b>{me.display_name}</b><div className="text-[13px] text-muted">{R} · {me.username}</div></div>
          {me.role !== "viewer" && <>
            <button role="menuitem" className="flex w-full items-center gap-2 rounded-2xl px-3 py-2.5 hover:bg-card cursor-pointer" onClick={() => { setOpen(false); setDlg("pw"); }}><KeyRound size={16} />เปลี่ยนรหัสผ่าน</button>
            <button role="menuitem" className="flex w-full items-center gap-2 rounded-2xl px-3 py-2.5 hover:bg-card cursor-pointer" onClick={() => { setOpen(false); setDlg("pin"); }}><Lock size={16} />เปลี่ยน PIN</button>
          </>}
          <button role="menuitem" className="flex w-full items-center gap-2 rounded-2xl px-3 py-2.5 hover:bg-card cursor-pointer text-red" onClick={logout}><LogOut size={16} />ออกจากระบบ</button>
        </div>
      )}
      {dlg === "pw" && <PasswordDialog onClose={() => setDlg(null)} />}
      {dlg === "pin" && <PinChangeDialog onClose={() => setDlg(null)} />}
    </div>
  );
}

function BellMenu() {
  const { S } = useApp(); const [open, setOpen] = useState(false); const [items, setItems] = useState<any[] | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { const c = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); }; addEventListener("mousedown", c); return () => removeEventListener("mousedown", c); }, []);
  const toggle = async () => { const o = !open; setOpen(o); if (o) { setItems(null); setItems((await api("/incidents?days=7&limit=8").catch(() => ({ items: [] }))).items); } };
  return (
    <div className="relative" ref={ref}>
      <button className="relative size-11 grid place-items-center rounded-full bg-canvas border border-line cursor-pointer" aria-label={`การแจ้งเตือน ยังไม่ปิด ${S?.open_count || 0} เรื่อง`} onClick={toggle}>
        <Bell size={18} />{!!S?.open_count && <span className="absolute -right-1 -top-1 min-w-5 h-5 px-1 rounded-full bg-red text-white text-[11px] font-bold grid place-items-center">{S.open_count}</span>}
      </button>
      {open && <div className="absolute right-0 top-14 z-40 w-80 rounded-3xl bg-canvas p-2 shadow-xl border border-line">
        <div className="px-3 py-2 font-semibold">เหตุการณ์ล่าสุด</div>
        {items == null ? <p className="px-3 py-4 text-muted">กำลังโหลด…</p> : items.length ? items.map((i) => (
          <a key={i.id} href={`#/incidents/${i.id}`} onClick={() => setOpen(false)} className="flex items-center gap-2 rounded-2xl px-3 py-2 hover:bg-card no-underline">
            <LevelChip level={i.level} /><span className="flex-1 truncate">{title(i)}</span><span className="text-[12px] text-muted">{fWhen(i.started_at)}</span></a>
        )) : <p className="px-3 py-4 text-muted">ไม่มีเหตุการณ์ใน 7 วัน</p>}
        <a href="#/incidents" onClick={() => setOpen(false)} className="block text-center rounded-2xl px-3 py-2 hover:bg-card text-sm">ดูทั้งหมด</a>
      </div>}
    </div>
  );
}

function DemoPanel() {
  const { S, scenes, running, me, demoSeed, setDemoSeed, showErr, toast, bump } = useApp(); const [open, setOpen] = useState(false);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (!S?.demo || (e.target as HTMLElement).closest?.("input,select,textarea") || location.hash.startsWith("#/settings") || document.querySelector("[role=dialog]")) return;
      if (/^[1-7]$/.test(e.key) && scenes?.some((s) => s.id === +e.key)) play(+e.key);
      else if (e.key === "0" && me?.role === "owner") reset();
    };
    addEventListener("keydown", k); return () => removeEventListener("keydown", k);
  });
  if (!S?.demo || !scenes || me?.role === "viewer") return null;
  const play = (n: number) => api(`/demo/play/${n}`, { method: "POST" }).then(() => { if (location.hash.replace(/^#\/?/, "")) location.hash = "#/"; }).catch(showErr);
  const reset = (seed?: boolean) => api(`/demo/reset${seed == null ? "" : `?seed=${seed}`}`, { method: "POST" })
    .then((r) => { setDemoSeed(r.seed); bump(); toast({ app: "sys", title: r.seed ? "ล้างแล้ว ใส่ข้อมูลตัวอย่าง 7 วัน" : "ล้างแล้ว เริ่มจาก 0" }); }).catch(showErr);
  return (
    <div className="fixed bottom-24 lg:bottom-5 left-4 lg:left-28 z-30">
      {open ? (
        <div className="w-[min(360px,calc(100vw-32px))] rounded-[28px] bg-canvas p-4 shadow-2xl border border-line">
          <div className="flex items-center mb-2"><b className="flex items-center gap-2"><FlaskConical size={16} />แผงนำเสนอ</b><button className="ml-auto btn btn-sm" onClick={() => setOpen(false)}>ซ่อน</button></div>
          <div className="flex flex-col gap-1.5">
            {scenes.map((s) => <button key={s.id} className={`flex items-center gap-3 rounded-2xl px-3 py-2 text-left cursor-pointer ${running === s.id ? "bg-acc-tint" : "bg-card hover:bg-card2"}`} onClick={() => play(s.id)}><kbd className="rounded-md bg-canvas px-2 text-[12px] font-semibold">{s.id}</kbd>{s.name}</button>)}
            {me?.role === "owner" && <>
              <button className="flex items-center gap-3 rounded-2xl px-3 py-2 text-left cursor-pointer bg-card hover:bg-card2" onClick={() => reset()}><kbd className="rounded-md bg-canvas px-2 text-[12px] font-semibold">0</kbd>ล้างข้อมูลและเริ่มใหม่</button>
              <label className="flex items-center gap-2 px-1 pt-1 text-sm"><input type="checkbox" checked={demoSeed} onChange={(e) => reset(e.target.checked)} />ใส่ข้อมูลตัวอย่างย้อนหลัง 7 วัน</label>
            </>}
          </div>
          <p className="text-[12px] text-muted mt-2">ฉากส่งข้อมูลเข้า backend ผ่านเส้นทางเดียวกับ pipeline จริง · ปุ่มลัด 1–7, 0</p>
        </div>
      ) : <button className="btn btn-solid shadow-lg" onClick={() => setOpen(true)}><FlaskConical size={16} />แผงนำเสนอ</button>}
    </div>
  );
}

function SirenFab() {
  const { S, me, pin, setS } = useApp();
  if (!S?.siren || me?.role === "viewer") return null;
  return <button className="fixed right-5 bottom-24 lg:bottom-6 z-30 btn bg-red text-white border-red shadow-xl min-h-14 px-6" onClick={() => pin("ปิดไซเรน", "ไซเรนจะหยุดทันที ระบบยังเฝ้าระวังต่อ", async (p) => setS(await api("/alarm/silence", { method: "POST", body: { pin: p } })))}>
    <Siren size={20} />ปิดไซเรน <small className="num">ดับเองใน {mmss(secsLeft(S.siren.ends_at))}</small></button>;
}

export function Shell({ route, children }: { route: string; children: ReactNode }) {
  const { S, theme, setTheme, wsOk } = useApp();
  const p = route.split("/")[0];
  const [t, d] = TITLES[p] || TITLES[""];
  const isCur = (href: string) => (href === "#/" ? !p : href.startsWith("#/" + p) && !!p);
  return (
    <div className="min-h-dvh lg:p-4">
      <a href="#content" className="sr-only focus:not-sr-only">ข้ามไปเนื้อหา</a>
      <div className="lg:min-h-[calc(100dvh-32px)] lg:rounded-[36px] bg-canvas flex">
        <aside className="hidden lg:flex w-[84px] shrink-0 flex-col items-center gap-3 py-6" aria-label="เมนูหลัก">
          <div className="size-12 rounded-2xl bg-solid text-solid-ink grid place-items-center mb-3" title={APP.name}><ShieldCheck size={22} /></div>
          {S?.demo && <span title="โหมดสาธิต" className="text-amber"><FlaskConical size={16} /></span>}
          <nav className="flex flex-col items-center gap-2">{NAV.map(([href, tt, Ic]) => (
            <a key={href} href={href} title={tt} aria-current={isCur(href) ? "page" : undefined}
              className={`relative size-12 grid place-items-center rounded-2xl ${isCur(href) ? "bg-solid text-solid-ink" : "text-muted hover:bg-card"}`}>
              <Ic size={20} /><span className="sr-only">{tt}</span>
              {href === "#/incidents" && !!S?.open_count && <span className="absolute -right-0.5 -top-0.5 size-5 rounded-full bg-red text-white text-[11px] font-bold grid place-items-center">{S.open_count}</span>}
            </a>))}</nav>
          <div className="mt-auto flex flex-col items-center gap-3">
            <a href="#/settings/notify" title="ตั้งค่าการแจ้งเตือน" className="size-12 grid place-items-center rounded-2xl text-muted hover:bg-card"><MessageSquare size={20} /><span className="sr-only">ตั้งค่าการแจ้งเตือน</span></a>
            <div className="mascot-slot hidden" aria-hidden />
            <UserMenu up />
          </div>
        </aside>
        <div className="flex-1 min-w-0 flex flex-col gap-4 p-4 lg:p-5 lg:pl-1 pb-28 lg:pb-5">
          <StatusBand />
          <header className="flex items-center gap-3 flex-wrap">
            <div className="flex-1 min-w-0"><h1 className="text-[26px] font-semibold tracking-tight">{t}</h1><p className="text-sm text-muted">{d}</p></div>
            <span className="hidden md:flex items-center gap-2 text-[13px] text-muted"><i className={`size-2 rounded-full ${wsOk ? "bg-acc" : "bg-amber"}`} />{wsOk ? "เชื่อมต่อแล้ว" : "กำลังเชื่อมต่อ"}</span>
            <span className="hidden md:block text-right"><b className="num block leading-tight">{fT(new Date(nowMs()).toISOString())}</b><span className="text-[12px] text-muted">{fLong(nowMs())}</span></span>
            <button className="size-11 grid place-items-center rounded-full bg-canvas border border-line cursor-pointer" aria-label={theme === "dark" ? "ใช้ธีมสว่าง" : "ใช้ธีมมืด"} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>{theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}</button>
            <BellMenu />
            <div className="lg:hidden"><UserMenu /></div>
          </header>
          <main id="content" tabIndex={-1} className="flex flex-col gap-4 outline-none min-w-0">{children}</main>
        </div>
      </div>
      <nav className="lg:hidden fixed inset-x-3 bottom-3 z-30 flex justify-around rounded-[28px] bg-canvas/95 backdrop-blur p-2 shadow-xl border border-line" aria-label="เมนูหลัก">
        {[NAV[0], NAV[1], NAV[2], NAV[5]].map(([href, tt, Ic]) => (
          <a key={href} href={href} aria-current={isCur(href) ? "page" : undefined} className={`flex flex-col items-center gap-0.5 rounded-2xl px-3 py-1.5 text-[11px] min-w-14 ${isCur(href) ? "bg-solid text-solid-ink" : "text-muted"}`}><Ic size={20} />{tt === "สุขภาพระบบ" ? "สุขภาพ" : tt}</a>))}
        <MobileMore isCur={isCur} />
      </nav>
      <DemoPanel /><SirenFab />
    </div>
  );
}
function MobileMore({ isCur }: { isCur: (h: string) => boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative">
      <button className="flex flex-col items-center gap-0.5 rounded-2xl px-3 py-1.5 text-[11px] text-muted min-w-14" aria-expanded={open} onClick={() => setOpen(!open)}><MoreHorizontal size={20} />เพิ่มเติม</button>
      {open && <div className="absolute bottom-16 right-0 w-52 rounded-3xl bg-canvas p-2 shadow-xl border border-line">
        {[NAV[3], NAV[4], NAV[6]].map(([href, tt, Ic]) => <a key={href} href={href} onClick={() => setOpen(false)} className={`flex items-center gap-2 rounded-2xl px-3 py-2.5 ${isCur(href) ? "bg-card" : ""}`}><Ic size={18} />{tt}</a>)}
      </div>}
    </div>
  );
}
