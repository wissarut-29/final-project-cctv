/* ข้อความไทยของรหัสต่าง ๆ (ฐานข้อมูลเก็บแค่รหัส สเปก §2.2) · ยกมาจากหน้าเว็บเดิมให้ตรงกับระบบตอนนี้ */
export const APP = { name: "AI-IDS", sub: "ระบบตรวจจับผู้บุกรุกด้วยปัญญาประดิษฐ์" };
export type Level = "NORMAL" | "SUSPICIOUS" | "INTRUDER" | "FAIL_SAFE";
export const LV: Record<Level, { th: string; cls: string; dot: string }> = {
  NORMAL: { th: "ปกติ", cls: "bg-grey-tint text-grey", dot: "var(--grey)" },
  SUSPICIOUS: { th: "น่าสงสัย", cls: "bg-amber-tint text-amber", dot: "var(--amber)" },
  INTRUDER: { th: "ผู้บุกรุก", cls: "bg-red-tint text-red", dot: "var(--red)" },
  FAIL_SAFE: { th: "ระบบขัดข้อง", cls: "bg-purple-tint text-purple", dot: "var(--purple)" },
};
export const ST: Record<string, string> = { open: "ยังเปิดอยู่", acked: "รับทราบแล้ว", closed: "ปิดแล้ว" };
export const MODES: Record<string, { th: string }> = { home: { th: "อยู่บ้าน" }, away: { th: "ไม่อยู่บ้าน" } };
export const STATUS: Record<string, { title: string; tone: string }> = {
  off: { title: "ปิดการเฝ้า", tone: "grey" }, armed: { title: "เฝ้าอยู่", tone: "acc" },
  partial: { title: "เฝ้าบางส่วน", tone: "amber" }, down: { title: "ไม่ได้เฝ้า", tone: "red" }, unknown: { title: "ไม่ทราบสถานะ", tone: "grey" },
};
export const BEH: Record<string, string> = {
  delivery: "พนักงานส่งพัสดุหรือส่งอาหาร", person_passing: "บุคคลเดินผ่าน", person_left: "บุคคลออกจากพื้นที่", camera_online: "กล้องกลับมาใช้งานได้",
  loitering: "บุคคลเดินวนเวียนหน้าบ้าน", face_covered_in_zone: "บุคคลสวมหมวกนิรภัยหรือปิดบังใบหน้า",
  unclear: "ไม่สามารถระบุพฤติกรรมได้ชัดเจน",
  vlm_not_intrusion: "ข้ามแนวรั้ว แต่ VLM วิเคราะห์ว่าไม่ใช่การบุกรุก",
  fence_cross: "บุคคลเดินข้ามแนวรั้วเข้ามาในบ้าน", climbing: "บุคคลปีนรั้ว",
  camera_offline: "กล้องขาดการเชื่อมต่อ", camera_blocked: "มีสิ่งบดบังหน้ากล้อง", pipeline_down: "ตัวตรวจจับหยุดทำงาน",
  vlm_down: "แบบจำลองภาษาภาพไม่ตอบ", device_offline: "ตู้ควบคุมขาดการติดต่อ", disk_low: "พื้นที่ดิสก์ใกล้เต็ม", server_back: "เครื่องแม่ข่ายกลับมาทำงาน",
  night_entry: "บุคคลเข้าพื้นที่ช่วงกลางคืน (ข้อมูลเก่า)", front_door_short: "บุคคลหน้าประตูช่วงสั้น (ข้อมูลเก่า)",
  door_open_motion: "ประตูเปิด + PIR ตรวจพบ (ข้อมูลเก่า)", entry_pending: "ประตูเปิดระหว่างนับถอยหลัง (ข้อมูลเก่า)",
};
export const SRC: Record<string, string> = { "cam:front": "กล้องหน้าบ้าน", system: "ระบบ" };
export const VLM_STATE: Record<string, string> = { waiting: "กำลังรอ VLM วิเคราะห์", confirmed: "VLM ยืนยันการบุกรุก", rejected: "VLM ว่าไม่ใช่การบุกรุก", timeout: "VLM ไม่ตอบ ถือเป็นผู้บุกรุก" };
export const REASON: Record<string, string> = { pet: "สัตว์เลี้ยง", delivery: "คนส่งของ", household: "คนในบ้าน", vehicle: "รถ", shadow_light: "เงาหรือแสง", weather: "ฝนหรือลม", other: "อื่น ๆ" };
export const VERDICT: Record<string, string> = { true_positive: "เหตุจริง", false_positive: "แจ้งเตือนผิด", uncertain: "ไม่แน่ใจ" };
export const COMP: Record<string, string> = { "cam:front": "กล้องหน้าบ้าน (go2rtc)", pipeline: "ตัวตรวจจับ YOLO11", vlm: "แบบจำลองภาษาภาพ", esp32: "ตู้ควบคุม ESP32", disk: "พื้นที่ดิสก์", db: "ฐานข้อมูล" };
export const OBJ_TH: Record<string, string> = { person: "บุคคลทั่วไป", helmet: "หมวกนิรภัย", face_covered: "ใบหน้าที่มีสิ่งปิดบัง", delivery_item: "กล่องพัสดุ/ถุงอาหาร", motorcycle: "รถจักรยานยนต์" };
export const ZK: Record<string, { th: string; min: number; color: string }> = {
  fence_line: { th: "เส้นรั้ว", min: 2, color: "#3DBE83" }, watch: { th: "พื้นที่เฝ้าระวัง", min: 3, color: "#F4B740" },
  ignore: { th: "พื้นที่ยกเว้น", min: 3, color: "#C9D3CE" }, privacy_mask: { th: "บังความเป็นส่วนตัว", min: 3, color: "#8C93A0" },
};
export const DAYS = ["จ.", "อ.", "พ.", "พฤ.", "ศ.", "ส.", "อา."];
export const SRC_TYPE: Record<string, string> = { url: "URL (ภาพหรือวิดีโอ)", sample: "ไฟล์ในเครื่อง (web/samples)", go2rtc: "สตรีมจาก go2rtc", demo: "ภาพจำลอง (ไม่มีกล้องจริง)" };
export const ACT_TH: Record<string, string> = { siren_on: "ไซเรนเปิด", siren_off: "ไซเรนปิด", light_on: "ไฟ LED กล้องเปิด", siren_pending: "เริ่มนับถอยหลังไซเรน", siren_cancel: "ยกเลิกไซเรน", vlm_timeout: "VLM ไม่ตอบ", siren_noack: "ตู้ควบคุมไม่ตอบคำสั่งไซเรน", camera_siren_on: "เปิดไซเรนกล้องสำรอง", siren_sound_ok: "ไมค์กล้องได้ยินไซเรนตู้", siren_no_sound: "ไซเรนตู้ไม่มีเสียง → ใช้ไซเรนกล้อง", siren_sound_na: "ตรวจเสียงไซเรนไม่ได้ (ไม่มีเสียงจากกล้อง)", siren_current_ok: "มีกระแสไหลผ่านไซเรนตู้", siren_no_current: "ไซเรนตู้ไม่มีกระแส → ใช้ไซเรนกล้อง", siren_overcurrent: "กระแสไซเรนตู้เกิน (สายช็อต?) → ใช้ไซเรนกล้อง", siren_current_na: "วัดกระแสไซเรนไม่ได้ (ไม่พบ INA219)" };
export const SRC_TH2: Record<string, string> = { policy: "ระบบตัดสิน", user: "ผู้ใช้", system: "ระบบ", test: "ทดสอบ", vlm: "VLM", mode: "เปลี่ยนโหมด" };
export const title = (i: { behavior: string }) => BEH[i.behavior] || i.behavior;
export const BOXC: Record<string, string> = { INTRUDER: "#FF5A5A", SUSPICIOUS: "#F4B740", NORMAL: "#C9D3CE" };
