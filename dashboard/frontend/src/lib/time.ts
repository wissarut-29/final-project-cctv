/* เวลา: ฐานข้อมูลเก็บ UTC แสดงเวลาไทย ปี พ.ศ. · SKEW = เวลาเซิร์ฟเวอร์ − เวลาเครื่องนี้ */
export const TZ = "Asia/Bangkok";
let SKEW = 0;
export const setSkew = (serverIso: string) => { SKEW = Date.parse(serverIso) - Date.now(); };
export const nowMs = () => Date.now() + SKEW;
export const fT = (iso?: string | null) => (iso ? new Date(iso).toLocaleTimeString("th-TH", { timeZone: TZ, hour12: false }) : "–");
export const fHM = (iso?: string | null) => (iso ? new Date(iso).toLocaleTimeString("th-TH", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false }) : "–");
export const fD = (ms: number) => new Date(ms).toLocaleDateString("th-TH", { timeZone: TZ, weekday: "short", day: "numeric", month: "short", year: "numeric" });
export const fLong = (ms: number) => new Date(ms).toLocaleDateString("th-TH", { timeZone: TZ, day: "numeric", month: "long", year: "numeric" });
const dayKey = (ms: number) => new Date(ms).toLocaleDateString("en-CA", { timeZone: TZ });
export function fDay(iso: string) {
  const k = dayKey(Date.parse(iso));
  if (k === dayKey(nowMs())) return "วันนี้";
  if (k === dayKey(nowMs() - 864e5)) return "เมื่อวาน";
  return new Date(iso).toLocaleDateString("th-TH", { timeZone: TZ, weekday: "short", day: "numeric", month: "short" });
}
export const fWhen = (iso?: string | null) => (iso ? `${fDay(iso)} ${fHM(iso)}` : "–");
export const mmss = (s: number) => `${Math.floor(Math.max(0, s) / 60)}:${String(Math.max(0, Math.floor(s)) % 60).padStart(2, "0")}`;
export const secsLeft = (iso: string) => Math.max(0, Math.round((Date.parse(iso) - nowMs()) / 1000));
export const hourNow = () => +new Date(nowMs()).toLocaleString("en-GB", { timeZone: TZ, hour: "2-digit", hour12: false }) % 24;
export function daysToQuotaReset() {
  const d = new Date(new Date(nowMs()).toLocaleString("en-US", { timeZone: TZ }));
  const next = new Date(d.getFullYear(), d.getMonth() + 1, 1);
  return Math.max(1, Math.ceil((next.getTime() - d.getTime()) / 864e5));
}
export const fSec = (s?: number | null) => (s == null ? "–" : s < 90 ? `${s} วินาที` : s < 5400 ? `${Math.round(s / 60)} นาที` : `${Math.round(s / 3600)} ชั่วโมง`);
export const fUptime = (s?: number | null) => (s == null ? "–" : s < 3600 ? `${Math.round(s / 60)} นาที` : s < 86400 ? `${Math.floor(s / 3600)} ชม. ${Math.round((s % 3600) / 60)} นาที` : `${Math.floor(s / 86400)} วัน ${Math.floor((s % 86400) / 3600)} ชม.`);
export const fBytes = (b?: number | null) => (b == null ? "–" : b < 1048576 ? `${(b / 1024).toFixed(0)} KB` : `${(b / 1048576).toFixed(1)} MB`);
