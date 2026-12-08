/* รายงาน: ตัวชี้วัดเทียบเกณฑ์ในเล่ม (ไม่มีส่งออกไฟล์ตามขอบเขตในเล่ม) */
import { CheckCircle2, Clock, XCircle } from "lucide-react";
import { api } from "../lib/api";
import { useData } from "../lib/useData";
import { useApp } from "../state";
import { Card, Loading, Note } from "../components/ui";

export function Reports() {
  const { S } = useApp();
  const [d] = useData(async () => { const [q, h] = await Promise.all([api("/stats/quality?days=7"), api("/health")]); return { q, h }; });
  if (!d) return <Loading />;
  const { q, h } = d, pct = (v: number | null) => (v == null ? "ยังไม่มีข้อมูล" : `${Math.round(v * 100)}%`);
  const fps = h.components?.find((c: any) => c.component === "pipeline")?.metrics?.fps;
  const K: [string, string, string, string, boolean | null][] = [
    ["Accuracy การจำแนกพฤติกรรม 4 แบบ", "ฉากทดสอบที่จำแนกถูก ÷ ฉากทดสอบทั้งหมด (เล่ม 1.3.4 ข้อ 3)", "เฉลี่ยทุกพฤติกรรม ≥ 80%", "ต้องมีตาราง test_runs (ขั้นถัดไป)", null],
    ["Precision ของการแจ้งเตือน", "เหตุจริง ÷ (เหตุจริง + แจ้งเตือนผิด)", "≥ 80%", `${pct(q.precision)} (${q.tp ?? 0}/${(q.tp ?? 0) + (q.fp ?? 0)})`, q.precision == null ? null : q.precision >= 0.8],
    ["แจ้งเตือนผิดต่อวัน", "นับจากป้ายที่เจ้าของบ้านติด", "≤ 2 ครั้ง/วัน", `${q.false_per_day ?? "–"} ครั้ง/วัน`, q.false_per_day == null ? null : q.false_per_day <= 2],
    ["เวลาแจ้งเตือน LINE (ส่งออก)", "t_notified − t_detect รวมเวลารอ VLM", "≤ 15 วิ (ยังไม่ลงเล่ม)", q.latency_p95_s == null ? "ยังไม่มีข้อมูล" : `p50 ${q.latency_p50_s} วิ · p95 ${q.latency_p95_s} วิ`, q.latency_p95_s == null ? null : q.latency_p95_s <= 15],
    ["เวลาสั่งไซเรน", "ครบเวลาหน่วง 30 วิ → ESP32 ack", "≤ 2 วิ (ยังไม่ลงเล่ม)", "รอ MQTT + ESP32 จริง", null],
    ["ความเร็วตัวตรวจจับ", "TensorRT ขณะรันพร้อม VLM", "≥ 15 FPS ต่อกล้อง", fps ? `${fps} FPS (จาก heartbeat)` : "รอ pipeline จริง", null],
  ];
  return (
    <>
      <Note>ค่าในตารางคำนวณจากฐานข้อมูลจริงของระบบ{S.demo ? " แต่ตอนนี้ข้อมูลมาจากโหมดสาธิตและตัวจำลอง ไม่ใช่การติดตั้งจริง" : ""} · เวลาแจ้งเตือนคือเวลาที่ระบบส่ง LINE ออก ไม่ใช่เวลาที่ข้อความถึงมือถือ</Note>
      <Card title="ตัวชี้วัดตามตารางที่ 3.20" action={<span className="text-muted">{q.labelled ?? 0} จาก {q.total ?? 0} เรื่องติดป้ายแล้ว</span>}>
        <div className="grid gap-3 md:grid-cols-2">{K.map((k) => (
          <div key={k[0]} className="rounded-3xl bg-canvas p-4 flex flex-col gap-1">
            <div className="flex items-start gap-2"><b className="flex-1">{k[0]}</b>
              {k[4] === true ? <span className="chip bg-acc-tint text-acc"><CheckCircle2 size={14} />ผ่าน</span> : k[4] === false ? <span className="chip bg-red-tint text-red"><XCircle size={14} />ยังไม่ผ่าน</span> : <span className="chip bg-grey-tint text-grey"><Clock size={14} />รอข้อมูล</span>}</div>
            <span className="text-[13px] text-muted">{k[1]}</span>
            <div className="flex justify-between gap-3 mt-2 text-sm"><span className="text-muted">เป้าหมาย {k[2]}</span><b className="num text-right">{k[3]}</b></div>
          </div>))}</div>
      </Card>
    </>
  );
}
