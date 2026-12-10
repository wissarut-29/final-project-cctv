/* หน้าเข้าสู่ระบบแบบการ์ดแบ่งครึ่ง (ตามภาพอ้างอิง) · ซ้ายภาพบ้านจริง (Unsplash License) + ช่องมาสคอตที่ผู้ใช้จะส่งมา
   ไม่มี Google / Facebook / สมัครสมาชิก / ลืมรหัสผ่านแบบอีเมล: บัญชีสร้างโดยผู้ดูแลระบบ ลืมรหัสต้องรีเซ็ตที่เครื่องแม่ข่าย */
import { useEffect, useState } from "react";
import { Eye, EyeOff, ShieldCheck } from "lucide-react";
import { api } from "../lib/api";
import { APP } from "../lib/labels";

export function Login() {
  const [u, setU] = useState(""); const [p, setP] = useState(""); const [show, setShow] = useState(false);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState<any[]>([]);
  useEffect(() => { api("/demo/accounts").then((r) => setDemo(r.items || [])).catch(() => {}); }, []);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { await api("/auth/login", { method: "POST", body: { username: u, password: p } }); location.hash = "#/"; location.reload(); } // โหลดใหม่ให้ได้ /status + /config ครบ (เดิมหน้าตั้งค่าว่างจนกว่าจะรีเฟรช)
    catch (er) { setErr((er as Error).message); setBusy(false); }
  };
  return (
    <div className="min-h-dvh grid place-items-center p-4 lg:p-8">
      <div className="w-full max-w-[1080px] rounded-[36px] bg-canvas p-3 lg:p-4 shadow-[0_30px_80px_-30px_rgba(0,0,0,.25)] grid lg:grid-cols-2 gap-4">
        <section className="relative overflow-hidden rounded-[28px] min-h-[260px] lg:min-h-[620px] p-8 lg:p-10 flex flex-col justify-between text-white"
          style={{ background: "#0E141D url('assets/login-house.webp') center/cover no-repeat" }}>
          <div className="absolute inset-0 bg-gradient-to-b from-black/20 via-black/35 to-black/80" aria-hidden />
          <div className="relative flex items-center gap-2 font-semibold"><span className="size-10 rounded-2xl bg-white/90 text-[#121417] grid place-items-center"><ShieldCheck size={20} /></span>{APP.name}</div>
          <div className="relative">
            <h1 className="text-[34px] lg:text-[42px] font-bold leading-[1.25]">ดูแลบ้านได้<br /><span className="underline decoration-acc decoration-4 underline-offset-8">จากหน้าจอเดียว</span></h1>
            <p className="mt-4 max-w-[40ch] text-white/85">ตรวจสถานะการเฝ้า ดูภาพกล้องหน้าบ้าน และทบทวนเหตุการณ์ที่ระบบตรวจพบ</p>
            <div className="mascot-slot hidden" aria-hidden />
          </div>
          <p className="relative text-[12px] text-white/75">ต้นแบบระบบ · โครงงานปริญญานิพนธ์ · ภาพ: <a className="underline" href="https://unsplash.com/photos/4ojhpgKpS68" target="_blank" rel="noreferrer">Pixasquare / Unsplash</a></p>
        </section>
        <section className="flex flex-col justify-center px-4 py-6 lg:px-14">
          <div className="mx-auto mb-6 flex items-center gap-2 font-bold text-xl"><span className="size-11 rounded-full bg-solid text-solid-ink grid place-items-center"><ShieldCheck size={20} /></span>{APP.name}</div>
          <h2 className="text-center text-[32px] font-bold">ยินดีต้อนรับกลับ</h2>
          <p className="text-center text-muted mb-8">เข้าสู่ระบบด้วยบัญชีของคุณ</p>
          <form className="flex flex-col gap-3" onSubmit={submit}>
            <label className="sr-only" htmlFor="lg-u">ชื่อผู้ใช้</label>
            <input id="lg-u" className="input min-h-14" placeholder="ชื่อผู้ใช้" autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} required />
            <label className="sr-only" htmlFor="lg-p">รหัสผ่าน</label>
            <div className="relative"><input id="lg-p" className="input min-h-14 pr-12" placeholder="รหัสผ่าน" type={show ? "text" : "password"} autoComplete="current-password" value={p} onChange={(e) => setP(e.target.value)} required />
              <button type="button" className="absolute right-3 top-1/2 -translate-y-1/2 p-2 text-muted cursor-pointer" aria-label={show ? "ซ่อนรหัสผ่าน" : "แสดงรหัสผ่าน"} onClick={() => setShow(!show)}>{show ? <EyeOff size={18} /> : <Eye size={18} />}</button></div>
            <p className="text-right text-[13px] text-muted">ลืมรหัสผ่าน ให้เจ้าของบ้านรีเซ็ตที่เครื่องแม่ข่าย</p>
            <p className="min-h-5 text-sm text-red" role="alert">{err}</p>
            <button className="btn btn-solid min-h-14 text-base" disabled={busy}>{busy ? "กำลังเข้าสู่ระบบ…" : "เข้าสู่ระบบ"}</button>
          </form>
          {!!demo.length && (
            <div className="mt-8">
              <div className="flex items-center gap-3 text-[13px] text-muted"><i className="h-px flex-1 bg-line" />บัญชีสาธิต กดเพื่อกรอกให้<i className="h-px flex-1 bg-line" /></div>
              <div className="grid grid-cols-2 gap-3 mt-3">{demo.map((a) => (
                <button key={a.username} type="button" className="rounded-2xl border border-line px-4 py-3 text-left hover:bg-card cursor-pointer" onClick={() => { setU(a.username); setP(a.password); }}>
                  <b>{a.role}</b><div className="text-[12px] text-muted num">{a.username} / {a.password} · PIN {a.pin}</div></button>))}</div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
