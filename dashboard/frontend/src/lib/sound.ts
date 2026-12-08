/* เสียงเตือนบนเครื่องนี้ (ตั้งแยกต่อเครื่อง) */
import { load } from "./store";
export const SOUNDS: Record<string, string> = { beep2: "บี๊บสองครั้ง", chime: "เสียงระฆัง", siren: "ไซเรนสั้น" };
export const soundPref = () => load("sound", { on: true, kind: "beep2", intruderOnly: false });
export function playAlertSound(level: string, force = false) {
  const p = soundPref();
  if (!force && (!p.on || (p.intruderOnly && level !== "INTRUDER"))) return;
  try {
    const ctx = new AudioContext(), t0 = ctx.currentTime;
    const tone = (f: number, at: number, dur: number, type: OscillatorType = "sine") => {
      const o = ctx.createOscillator(), g = ctx.createGain(); o.type = type; o.frequency.setValueAtTime(f, t0 + at);
      g.gain.setValueAtTime(0.0001, t0 + at); g.gain.exponentialRampToValueAtTime(0.25, t0 + at + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t0 + at + dur);
      o.connect(g).connect(ctx.destination); o.start(t0 + at); o.stop(t0 + at + dur + 0.05); return o;
    };
    if (p.kind === "chime") { tone(880, 0, 0.5); tone(660, 0.25, 0.7); }
    else if (p.kind === "siren") { const o = tone(700, 0, 1.2, "sawtooth"); o.frequency.linearRampToValueAtTime(1200, t0 + 0.6); o.frequency.linearRampToValueAtTime(700, t0 + 1.2); }
    else { tone(1000, 0, 0.15, "square"); tone(1000, 0.25, 0.15, "square"); }
    setTimeout(() => ctx.close(), 2000);
  } catch { /* เบราว์เซอร์ไม่อนุญาตเสียงจนกว่าผู้ใช้จะกดหน้าเว็บ */ }
}
