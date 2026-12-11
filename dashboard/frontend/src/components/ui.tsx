import { useEffect, useState, type ReactNode } from "react";
import { X, Delete, Lock } from "lucide-react";
import { LV, ST, type Level } from "../lib/labels";
import { useApp } from "../state";

export const LevelChip = ({ level, text }: { level: Level; text?: string }) => (
  <span className={`chip ${LV[level]?.cls || "bg-grey-tint text-grey"}`}><i className="size-2 rounded-full" style={{ background: LV[level]?.dot }} />{text ?? LV[level]?.th ?? level}</span>
);
export const StatusText = ({ s }: { s: string }) => <span className={s === "open" ? "text-red font-semibold" : "text-muted"}>{ST[s] || s}</span>;

export function Card({ title, action, children, className = "", pad = true, id }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; pad?: boolean; id?: string }) {
  return (
    <section className={`card ${className}`} aria-labelledby={id}>
      {title != null && <div className="flex items-center gap-3 px-5 pt-4 pb-2"><h2 id={id} className="text-[17px] font-semibold">{title}</h2><div className="ml-auto flex items-center gap-2 text-sm">{action}</div></div>}
      <div className={pad ? "px-5 pb-5 pt-2" : ""}>{children}</div>
    </section>
  );
}

export function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors cursor-pointer ${checked ? "bg-solid" : "bg-line"}`}>
      <span className={`absolute size-5 rounded-full bg-canvas shadow transition-transform ${checked ? "translate-x-6" : "translate-x-1"}`} />
    </button>
  );
}

export function Tile({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "ok" | "red" | "amber" | "purple" | "" }) {
  const t = tone === "ok" ? "text-acc" : tone === "red" ? "text-red" : tone === "amber" ? "text-amber" : tone === "purple" ? "text-purple" : "";
  return (
    <div className={`card p-5 ${tone === "red" ? "bg-red-tint" : ""}`}>
      <div className="text-sm text-muted">{label}</div>
      <div className={`tile-v mt-1 ${t}`}>{value}</div>
      {sub && <div className="text-[13px] text-muted mt-1">{sub}</div>}
    </div>
  );
}
export const Tiles = ({ children }: { children: ReactNode }) => <div className="grid gap-4 grid-cols-2 lg:grid-cols-4">{children}</div>;

export function Empty({ art, children }: { art?: string; children: ReactNode }) {
  return <div className="flex flex-col items-center gap-3 py-10 text-center text-muted">{art && <img src={art} alt="" className="w-40 opacity-90" />}<div>{children}</div></div>;
}
export const Loading = () => <div className="py-16 text-center text-muted">กำลังโหลด…</div>;
export const Note = ({ children }: { children: ReactNode }) => <p className="flex gap-2 text-[13px] text-muted"><span aria-hidden>ⓘ</span><span>{children}</span></p>;

export function SwRow({ title, help, checked, onChange, disabled }: { title: string; help?: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <div className="flex items-center gap-4 py-3 border-b border-line last:border-0">
      <div className="flex-1"><div className="font-medium">{title}</div>{help && <div className="text-[13px] text-muted">{help}</div>}</div>
      <Switch checked={checked} onChange={onChange} label={title} disabled={disabled} />
    </div>
  );
}
export function NumField({ label, value, min, max, step = 1, unit, help, onChange, disabled }: { label: string; value: number; min: number; max: number; step?: number; unit?: string; help?: string; onChange: (v: number) => void; disabled?: boolean }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="label">{label}{unit && <span className="text-muted font-normal"> · {unit}</span>}</span>
      <input className="input num" type="number" min={min} max={max} step={step} value={value} disabled={disabled}
        onChange={(e) => { if (e.target.value === "") return; onChange(Math.min(max, Math.max(min, +e.target.value))); }} />
      {help && <span className="text-[13px] text-muted">{help}</span>}
    </label>
  );
}
export function SaveRow({ changed, needPin, onReset, onSave }: { changed: boolean; needPin?: boolean; onReset: () => void; onSave: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3 pt-2">
      <span className={`text-sm ${changed ? "font-semibold" : "text-muted"}`} role="status">{changed ? "ยังไม่ได้บันทึก" : "บันทึกแล้ว"}</span>
      <div className="ml-auto flex gap-2"><button className="btn" type="button" onClick={onReset} disabled={!changed}>ยกเลิกการแก้</button>
        <button className="btn btn-solid" type="button" onClick={onSave} disabled={!changed}>{needPin && <Lock size={16} />}บันทึก{needPin ? " (ใส่ PIN)" : ""}</button></div>
    </div>
  );
}

export function Modal({ title, children, onClose, labelledBy = "m-h" }: { title: string; children: ReactNode; onClose: () => void; labelledBy?: string }) {
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && onClose(); addEventListener("keydown", k); return () => removeEventListener("keydown", k); }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-labelledby={labelledBy} className="w-full max-w-sm rounded-[28px] bg-canvas p-6 shadow-2xl">
        <h2 id={labelledBy} className="text-lg font-semibold mb-2">{title}</h2>{children}
      </div>
    </div>
  );
}

/* PIN 6 หลัก: กดครบ 6 ตัวส่งทันที · ผิดแสดงข้อความแล้วล้าง · ผิด 5 ครั้งเซิร์ฟเวอร์ล็อก 15 นาที */
export function PinDialog() {
  const { pinReq, closePin } = useApp();
  const [pin, setPin] = useState(""); const [busy, setBusy] = useState(false); const [msg, setMsg] = useState("");
  useEffect(() => { setPin(""); setMsg(""); setBusy(false); }, [pinReq]);
  const press = async (n: string) => {
    if (busy || !pinReq) return;
    const p = pin + n; setPin(p);
    if (p.length < 6) return;
    setBusy(true);
    try { await pinReq.submit(p); closePin(); } catch (e) { setBusy(false); setPin(""); setMsg((e as Error).message); }
  };
  useEffect(() => {
    if (!pinReq) return;
    const k = (e: KeyboardEvent) => { if (/^\d$/.test(e.key)) { e.stopPropagation(); press(e.key); } else if (e.key === "Backspace") setPin((x) => x.slice(0, -1)); };
    addEventListener("keydown", k, true); return () => removeEventListener("keydown", k, true);
  });
  if (!pinReq) return null;
  return (
    <Modal title={pinReq.title} onClose={closePin} labelledBy="pin-h">
      <p className="text-sm text-muted">{pinReq.desc}</p>
      <div className="flex justify-center gap-3 my-5" aria-label={`ใส่ PIN แล้ว ${pin.length} จาก 6 หลัก`}>
        {Array.from({ length: 6 }, (_, k) => <span key={k} className={`size-3.5 rounded-full border-2 border-solid ${k < pin.length ? "bg-solid" : ""}`} />)}
      </div>
      <p className="min-h-6 text-center text-sm text-red" role="alert">{busy ? "กำลังตรวจสอบ…" : msg}</p>
      <div className="grid grid-cols-3 gap-2 mt-2">
        {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((n) => <button key={n} type="button" className="h-14 rounded-2xl bg-card text-xl font-semibold cursor-pointer hover:bg-card2" onClick={() => press(n)}>{n}</button>)}
        <button type="button" className="h-14 rounded-2xl text-sm cursor-pointer hover:bg-card2" onClick={closePin}>ยกเลิก</button>
        <button type="button" className="h-14 rounded-2xl bg-card text-xl font-semibold cursor-pointer hover:bg-card2" onClick={() => press("0")}>0</button>
        <button type="button" aria-label="ลบ" className="h-14 rounded-2xl grid place-items-center cursor-pointer hover:bg-card2" onClick={() => setPin((x) => x.slice(0, -1))}><Delete size={20} /></button>
      </div>
      <p className="text-[12px] text-muted mt-4 text-center">ผิด 5 ครั้งใน 15 นาที บัญชีนี้จะใส่ PIN ไม่ได้ 15 นาที</p>
    </Modal>
  );
}

export function Toasts() {
  const { toasts, dismiss } = useApp();
  return (
    <div className="fixed right-4 top-4 z-40 flex w-[min(380px,calc(100vw-32px))] flex-col gap-2 pointer-events-none" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} role="status" className="pointer-events-auto rounded-3xl bg-canvas p-4 shadow-xl border border-line">
          <div className="flex items-center gap-2 text-[12px] text-muted">
            {t.app === "line" ? <><span className="rounded-md bg-[#06C755] px-1.5 text-[10px] font-bold text-white">LINE</span>LINE · AI-IDS</> : <>ระบบ</>}<span>· ตอนนี้</span>
            <button className="ml-auto cursor-pointer p-1" aria-label="ปิดข้อความ" onClick={() => dismiss(t.id)}><X size={14} /></button>
          </div>
          <div className="font-semibold mt-1">{t.title}</div>
          {t.body && <div className="text-sm text-muted whitespace-pre-line">{t.body}</div>}
          {t.note && <div className="text-[13px] text-amber mt-1">{t.note}</div>}
          {t.href && <a className="btn btn-solid btn-sm mt-3" href={t.href} onClick={() => dismiss(t.id)}>เปิดแดชบอร์ด</a>}
        </div>
      ))}
    </div>
  );
}

export function QuotaBar({ used, limit }: { used: number; limit: number }) {
  const pct = Math.min(100, (used / Math.max(1, limit)) * 100);
  return (
    <div>
      <div className="flex justify-between text-sm"><span>โควตา LINE เดือนนี้</span><span className="num">{used} / {limit} ข้อความ</span></div>
      <div className="mt-2 h-2.5 rounded-full bg-line overflow-hidden"><i className={`block h-full rounded-full ${pct >= 80 ? "bg-amber" : "bg-acc"}`} style={{ width: `${pct}%` }} /></div>
    </div>
  );
}
