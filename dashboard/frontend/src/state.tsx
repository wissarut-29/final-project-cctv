/* สถานะกลางของแอป: ผู้ใช้, สถานะสดจาก /ws, ค่าตั้ง, ข้อความเด้ง, หน้าต่าง PIN, ธีม
   พฤติกรรมเหมือนหน้าเว็บเดิม: status.tick ทุก 5 วิ · เงียบเกิน 12 วิ = "ไม่ทราบสถานะ" · 401 = กลับหน้าเข้าสู่ระบบ */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, setUnauthorizedHandler } from "./lib/api";
import { setSkew } from "./lib/time";
import { load, save } from "./lib/store";
import { BEH, LV, type Level } from "./lib/labels";
import { playAlertSound } from "./lib/sound";

export type Me = { id: number; username: string; display_name: string; role: "owner" | "member" | "viewer" };
export type Status = any;
export type Config = { version: number; detection: any; cameras: any[] };
export type Toast = { id: number; app: "line" | "sys"; title: string; body?: string; note?: string; href?: string };
type PinReq = { title: string; desc: string; submit: (pin: string) => Promise<unknown> };

type Ctx = {
  me: Me | null; setMe: (m: Me | null) => void; booted: boolean;
  S: Status | null; setS: (s: Status) => void; unknown: boolean; wsOk: boolean;
  config: Config | null; reloadConfig: () => Promise<void>;
  scenes: { id: number; name: string }[] | null; running: number | null; demoSeed: boolean; setDemoSeed: (b: boolean) => void;
  sysCfg: any; setSysCfg: (c: any) => void;
  toasts: Toast[]; toast: (t: Omit<Toast, "id">) => void; dismiss: (id: number) => void;
  /* ผู้ใช้สั่ง 11 ธ.ค. 69: ถาม PIN แค่ปิด/ยกเลิกไซเรน (need) · ที่เหลือทำเลย ยกเว้นงานย้อนกลับไม่ได้ถามยืนยันธรรมดา (confirm) */
  pin: (title: string, desc: string, submit: (pin: string) => Promise<unknown>, opt?: { need?: boolean; confirm?: boolean }) => void; pinReq: PinReq | null; closePin: () => void;
  theme: "light" | "dark"; setTheme: (t: "light" | "dark") => void;
  tick: number; dataVer: number; bump: () => void; configVer: number;
  showErr: (e: unknown) => void; logout: () => Promise<void>;
};
const C = createContext<Ctx>(null as any);
export const useApp = () => useContext(C);

export function AppProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [booted, setBooted] = useState(false);
  const [S, setSRaw] = useState<Status | null>(null);
  const [config, setConfig] = useState<Config | null>(null);
  const [scenes, setScenes] = useState<Ctx["scenes"]>(null);
  const [running, setRunning] = useState<number | null>(null);
  const [demoSeed, setDemoSeed] = useState(true);
  const [sysCfg, setSysCfg] = useState<any>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [pinReq, setPinReq] = useState<PinReq | null>(null);
  const [wsOk, setWsOk] = useState(false);
  const [lastMsg, setLastMsg] = useState(0);
  const [tick, setTick] = useState(0);
  const [dataVer, setDataVer] = useState(0);
  const [configVer, setConfigVer] = useState(0);
  const q = new URLSearchParams(location.search);
  const sysDark = matchMedia("(prefers-color-scheme: dark)").matches;
  const [theme, setThemeRaw] = useState<"light" | "dark">((q.get("theme") as any) || load("theme", null) || (sysDark ? "dark" : "light"));
  const ws = useRef<WebSocket | null>(null);
  const backoff = useRef(1000);
  const tid = useRef(1);

  const setTheme = (t: "light" | "dark") => { setThemeRaw(t); save("theme", t); };
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);

  const toast = useCallback((t: Omit<Toast, "id">) => {
    const id = tid.current++;
    setToasts((xs) => [{ ...t, id }, ...xs].slice(0, 3));
    setTimeout(() => setToasts((xs) => xs.filter((x) => x.id !== id)), 12000);
  }, []);
  const dismiss = (id: number) => setToasts((xs) => xs.filter((x) => x.id !== id));
  const showErr = useCallback((e: unknown) => toast({ app: "sys", title: "ทำรายการไม่สำเร็จ", body: (e as Error)?.message || String(e) }), [toast]);
  const setS = (s: Status) => { setSRaw(s); setSkew(s.server_time); setLastMsg(Date.now()); };
  const reloadConfig = useCallback(async () => { setConfig(await api("/config")); setConfigVer((v) => v + 1); }, []);
  const bump = useCallback(() => setDataVer((v) => v + 1), []);

  useEffect(() => { setUnauthorizedHandler(() => { setMe(null); if (!location.hash.startsWith("#/login")) location.hash = "#/login"; }); }, []);
  useEffect(() => { const t = setInterval(() => setTick((n) => n + 1), 1000); return () => clearInterval(t); }, []);

  // เริ่มต้น: /me → /status → /config → ฉากสาธิต
  useEffect(() => {
    if (me) return;
    (async () => {
      try {
        const m = await api<Me>("/me"); const s = await api("/status");
        setS(s); setMe(m);
        await Promise.all([reloadConfig(), api("/settings/system").then(setSysCfg).catch(() => {})]);
        if (s.demo && m.role !== "viewer") { const d = await api("/demo/scenes"); setScenes(d.scenes); setDemoSeed(d.seed !== false); setRunning(d.running); }
      } catch { /* ยังไม่ได้ล็อกอิน */ }
      setBooted(true);
    })();
  }, [me, reloadConfig]);

  // WebSocket สด (เชื่อมใหม่แบบหน่วงทวีคูณ สูงสุด 15 วิ)
  useEffect(() => {
    if (!me) return;
    let stop = false;
    const connect = () => {
      const w = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
      ws.current = w;
      w.onopen = () => { setWsOk(true); backoff.current = 1000; };
      w.onmessage = (m) => {
        setLastMsg(Date.now());
        const { type, data } = JSON.parse(m.data);
        if (type === "status") setS(data);
        else if (type === "incident") bump();
        else if (type === "notify") {
          playAlertSound(data.level);
          toast({ app: "line", title: `${LV[data.level as Level]?.th || ""}: ${BEH[data.behavior] || data.behavior}`, body: String(data.text || "").split("\n").slice(1).join("\n"),
            note: [data.status === "dry_run" ? "จำลองการส่ง: ยังไม่ได้ใส่ token ของบัญชีจริง" : "", data.status === "failed" ? `ส่งไม่สำเร็จ: ${data.error}` : "", data.status === "skipped" ? `ไม่ได้ส่ง: ${data.error}` : ""].filter(Boolean).join(" · "),
            href: data.incident_id ? `#/incidents/${data.incident_id}` : undefined });
          bump();
        } else if (type === "config") reloadConfig();
        else if (type === "watchdog") bump();
        else if (type === "demo") setRunning(data.running);
      };
      w.onclose = (e) => {
        setWsOk(false);
        if (stop) return;
        if (e.code === 4401) { setMe(null); location.hash = "#/login"; return; }
        setTimeout(connect, backoff.current); backoff.current = Math.min(backoff.current * 2, 15000);
      };
    };
    connect();
    const ping = setInterval(() => { if (ws.current?.readyState === 1) ws.current.send("ping"); }, 20000);
    return () => { stop = true; clearInterval(ping); ws.current?.close(); };
  }, [me, bump, reloadConfig, toast]);

  // ออกจากระบบเองเมื่อไม่ได้ใช้งาน (ค่าจาก ตั้งค่า → ระบบ)
  const lastAct = useRef(Date.now()); const warned = useRef(false);
  useEffect(() => {
    const on = () => { lastAct.current = Date.now(); warned.current = false; };
    ["pointerdown", "keydown", "wheel", "touchstart"].forEach((e) => addEventListener(e, on, { passive: true }));
    return () => ["pointerdown", "keydown", "wheel", "touchstart"].forEach((e) => removeEventListener(e, on));
  }, []);
  const logout = useCallback(async () => { await api("/auth/logout", { method: "POST" }).catch(() => {}); ws.current?.close(); setMe(null); setS(null as any); location.hash = "#/login"; }, []);
  useEffect(() => {
    if (!me || !sysCfg?.idle_logout_min || tick % 15) return;
    const idle = (Date.now() - lastAct.current) / 60000, lim = sysCfg.idle_logout_min;
    if (idle >= lim - 1 && !warned.current) { warned.current = true; toast({ app: "sys", title: "จะออกจากระบบใน 1 นาที", body: "แตะหน้าจอเพื่อใช้งานต่อ" }); }
    if (idle >= lim) { logout(); toast({ app: "sys", title: "ออกจากระบบแล้ว", body: `ไม่ได้ใช้งาน ${lim} นาที` }); }
  }, [tick, me, sysCfg, logout, toast]);

  const unknown = !wsOk || Date.now() - lastMsg > 12000;
  const value = useMemo<Ctx>(() => ({
    me, setMe, booted, S, setS, unknown, wsOk, config, reloadConfig, scenes, running, demoSeed, setDemoSeed, sysCfg, setSysCfg,
    toasts, toast, dismiss, pin: (title, desc, submit, opt) => {
      if (opt?.need) return setPinReq({ title, desc, submit });
      if (opt?.confirm && !window.confirm(`${title}\n\n${desc}`)) return;
      submit("").catch(showErr);
    }, pinReq, closePin: () => setPinReq(null),
    theme, setTheme, tick, dataVer, bump, configVer, showErr, logout,
  }), [me, booted, S, unknown, wsOk, config, reloadConfig, scenes, running, demoSeed, sysCfg, toasts, toast, pinReq, theme, tick, dataVer, bump, configVer, showErr, logout]);
  return <C.Provider value={value}>{children}</C.Provider>;
}
