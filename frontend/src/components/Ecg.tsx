/* เส้นคลื่นหัวใจของอุปกรณ์: ยอดคลื่น 1 ยอด = heartbeat 1 ครั้งที่มาถึงจริง (ไม่ได้สุ่ม)
   หน้าต่าง 60 วิ เลื่อนนุ่มด้วย CSS ระหว่างวินาที · ขาดสัญญาณ = เส้นแบนสีแดง
   แนวคิดจากตัวอย่าง EKG บน SitePoint/CodePen (เส้นวิ่ง + ไล่สีจางด้านหลัง) แต่ยอดคลื่นมาจากข้อมูลจริง */
import { useApp } from "../state";
import { TONE, type St } from "./NetworkMap";

const VW = 600, VH = 56, BASE = 32, PX = VW / 60; // 10 px ต่อวินาที

export function Ecg({ beats, st, id }: { beats: number[]; st: St; id: string }) {
  const { tick } = useApp();
  const now = Date.now();
  const c = TONE[st === "idle" ? "unknown" : st];
  const xs = beats.map((t) => VW - (now - t) / 1000 * PX).filter((x) => x > -12).sort((a, b) => a - b);
  let d = `M -20 ${BASE}`;
  for (const x of xs) d += ` L ${x - 9} ${BASE} L ${x - 6} ${BASE - 5} L ${x - 3} ${BASE + 3} L ${x} ${BASE - 26} L ${x + 3} ${BASE + 12} L ${x + 6} ${BASE} L ${x + 9} ${BASE - 4} L ${x + 13} ${BASE}`;
  d += ` L ${VW + 20} ${BASE}`;
  const fresh = xs.length && VW - xs[xs.length - 1] < 14; // เพิ่งเต้น
  return (
    <svg viewBox={`0 0 ${VW} ${VH}`} preserveAspectRatio="none" className="w-full h-12 block" aria-hidden>
      <defs>
        <linearGradient id={`ecg-${id}`} x1="0" x2="1">
          <stop offset="0" stopColor={c} stopOpacity="0" /><stop offset=".35" stopColor={c} stopOpacity=".55" /><stop offset="1" stopColor={c} stopOpacity="1" />
        </linearGradient>
      </defs>
      {/* ตารางจาง ๆ แบบจอมอนิเตอร์ */}
      {Array.from({ length: 13 }, (_, i) => <line key={i} x1={i * 50} y1={0} x2={i * 50} y2={VH} stroke="currentColor" strokeOpacity=".06" />)}
      <line x1={0} y1={BASE} x2={VW} y2={BASE} stroke="currentColor" strokeOpacity=".08" />
      <g key={tick} className="ecg-scroll">
        <path d={d} fill="none" stroke={`url(#ecg-${id})`} strokeWidth={2.4} strokeLinejoin="round" strokeLinecap="round"
          style={st === "ok" ? { filter: `drop-shadow(0 0 3px ${c})` } : undefined} strokeDasharray={st === "down" ? "6 6" : undefined} />
      </g>
      <circle cx={VW - 3} cy={fresh ? BASE - 10 : BASE} r={fresh ? 5 : 3.5} fill={c} className={fresh ? "ecg-dot" : ""} />
    </svg>
  );
}
