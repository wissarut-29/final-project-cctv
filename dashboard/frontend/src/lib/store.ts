/* ค่าที่จำไว้เฉพาะเครื่องนี้ (ธีม, เสียง, รูปแบบช่องกล้อง) · ใช้ไม่ได้ก็ใช้ค่าเริ่มต้น */
export function load<T>(k: string, d: T): T {
  try { const v = localStorage.getItem("aiids." + k); return v ? (JSON.parse(v) as T) : d; } catch { return d; }
}
export function save(k: string, v: unknown) {
  try { localStorage.setItem("aiids." + k, JSON.stringify(v)); } catch { /* ใช้ค่าเริ่มต้น */ }
}
export const clone = <T,>(o: T): T => JSON.parse(JSON.stringify(o));
