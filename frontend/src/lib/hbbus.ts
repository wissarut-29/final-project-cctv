/* ช่องส่ง heartbeat จาก WebSocket (state.tsx) ไปยัง HealthProvider โดยไม่ต้อง import วนกัน */
type Hb = { component: string; status: string; metrics: any; seen: string };
const subs = new Set<(h: Hb) => void>();
export const onHeartbeat = (f: (h: Hb) => void) => { subs.add(f); return () => { subs.delete(f); }; };
export const emitHeartbeat = (h: Hb) => subs.forEach((f) => f(h));
