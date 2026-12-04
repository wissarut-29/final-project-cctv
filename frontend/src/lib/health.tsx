/* สถานะสุขภาพชุดเดียวทั้งแอป: โหลด /health ครั้งแรก + ทุก 30 วิ (โควตา LINE ฯลฯ)
   แล้วอัปเดต heartbeat สดจาก WebSocket ทีละอุปกรณ์ · คำนวณสถานะอุปกรณ์ที่นี่ที่เดียว
   หน้าสุขภาพและแดชบอร์ดอ่านผลเดียวกันผ่าน useHealth() */
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "./api";
import { onHeartbeat } from "./hbbus";
import { nowMs } from "./time";
import { buildDevices } from "./devices";
import { useApp } from "../state";

type HealthCtx = { health: any | null; dev: ReturnType<typeof buildDevices> | null; beats: Record<string, number[]> };
const HC = createContext<HealthCtx>({ health: null, dev: null, beats: {} });
export const useHealth = () => useContext(HC);
const WINDOW = 60_000; // เก็บจังหวะย้อนหลัง 60 วิ สำหรับเส้นคลื่นหัวใจ

export function HealthProvider({ children }: { children: ReactNode }) {
  const { me, S, tick, dataVer } = useApp();
  const [base, setBase] = useState<any>(null);
  const [hb, setHb] = useState<Record<string, any>>({});
  const [beats, setBeats] = useState<Record<string, number[]>>({});

  useEffect(() => {
    if (!me) return;
    let live = true;
    const load = () => api("/health").then((r) => {
      if (!live) return;
      setBase(r);
      setHb((prev) => { const n = { ...prev }; for (const c of r.components) if (!n[c.component] || (c.seen && c.seen > (n[c.component].seen || ""))) n[c.component] = c; return n; });
    }).catch(() => {});
    load();
    const t = setInterval(load, 30_000);
    return () => { live = false; clearInterval(t); };
  }, [me, dataVer]);

  useEffect(() => onHeartbeat((h) => {
    setHb((prev) => ({ ...prev, [h.component]: { ...prev[h.component], ...h } }));
    const t = Date.now();
    setBeats((prev) => ({ ...prev, [h.component]: [...(prev[h.component] || []).filter((x) => x > t - WINDOW), t] }));
  }), []);

  const health = useMemo(() => {
    if (!base) return null;
    const order: string[] = base.components.map((c: any) => c.component);
    const components = order.map((k) => { const c = hb[k] || { component: k, status: "unknown", metrics: {} };
      return { ...c, age_s: c.seen ? Math.max(0, Math.round((nowMs() - Date.parse(c.seen)) / 1000)) : null }; });
    return { ...base, components };
    // tick: อายุ heartbeat นับใหม่ทุกวินาที
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [base, hb, tick]);
  const dev = useMemo(() => (health && S ? buildDevices(health, S) : null), [health, S]);
  return <HC.Provider value={{ health, dev, beats }}>{children}</HC.Provider>;
}
