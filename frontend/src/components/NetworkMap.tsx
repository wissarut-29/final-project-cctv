/* ผังระบบ 2.5D บนภาพบ้าน: ภาพเอียงตามเมาส์ · ท่อแสงมีแพ็กเก็ตไหลตามทิศข้อมูล · Wi-Fi เป็นคลื่น
   · ป้ายสถานะลอยเหนืออุปกรณ์ (คลิกเพื่อเลือก รายละเอียดแสดงใต้ภาพโดยหน้าที่เรียกใช้)
   พิกัดอิงภาพ health/house.webp ขนาด 1672×941 · เส้นเดินตามแกน isometric ของภาพ */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Check, Minus, TriangleAlert, X } from "lucide-react";

export type St = "ok" | "degraded" | "down" | "unknown" | "idle";
export type Dev = { id: string; name: string; short: string; img: string; x: number; y: number; st: St; chip: string; lines: ReactNode[]; below?: boolean };
export type Link = { id: string; pts: [number, number][]; st: St; kind: "cable" | "power"; active?: boolean; brk?: [number, number] };
export type Wifi = { from: [number, number]; to: [number, number]; st: St };
/* heartbeat 1 ครั้ง: คลื่นวงกลมที่อุปกรณ์ (เรดาร์) + หัวใจดวงเล็กวิ่งไปเครื่องแม่ข่ายตามเส้นทางจริง */
export type Beat = { id: string; at: number; x: number; y: number; route?: [number, number][] };

const W = 1672, H = 941;
export const TONE: Record<St, string> = { ok: "#22c55e", degraded: "#f5a524", down: "#ef4444", unknown: "#98a2b3", idle: "#98a2b3" };
const ICON: Record<St, ReactNode> = { ok: <Check size={13} strokeWidth={3.5} />, degraded: <TriangleAlert size={12} strokeWidth={3} />, down: <X size={13} strokeWidth={3.5} />, unknown: <Minus size={13} strokeWidth={3.5} />, idle: <Minus size={13} strokeWidth={3.5} /> };

/* เส้นหักมุมฉากแบบมุมมน */
function rounded(pts: [number, number][], r = 16) {
  let d = `M ${pts[0][0]} ${pts[0][1]}`;
  for (let i = 1; i < pts.length - 1; i++) {
    const [px, py] = pts[i - 1], [cx, cy] = pts[i], [nx, ny] = pts[i + 1];
    const l1 = Math.hypot(cx - px, cy - py), l2 = Math.hypot(nx - cx, ny - cy), k = Math.min(r, l1 / 2, l2 / 2);
    d += ` L ${cx - ((cx - px) / l1) * k} ${cy - ((cy - py) / l1) * k} Q ${cx} ${cy} ${cx + ((nx - cx) / l2) * k} ${cy + ((ny - cy) / l2) * k}`;
  }
  const [lx, ly] = pts[pts.length - 1];
  return d + ` L ${lx} ${ly}`;
}

function useReducedMotion() {
  const [r, setR] = useState(() => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches);
  useEffect(() => { const m = matchMedia("(prefers-reduced-motion: reduce)"); const f = () => setR(m.matches); m.addEventListener("change", f); return () => m.removeEventListener("change", f); }, []);
  return r;
}

function Pipe({ l, still }: { l: Link; still: boolean }) {
  const d = rounded(l.pts), id = `nm-${l.id}`;
  if (l.kind === "power") {
    // สายไฟ 12V จริง: ดำคู่แดง ไม่เรืองแสง · มีประจุแดงวิ่งเฉพาะตอนไซเรนดัง
    return (
      <g>
        <path id={id} d={d} stroke="#1f2328" strokeWidth={6} fill="none" strokeLinecap="round" strokeLinejoin="round" />
        <path d={d} stroke="#d92d20" strokeWidth={2.5} fill="none" strokeLinecap="round" strokeLinejoin="round" transform="translate(3 -1.5)" />
        {l.active && [0, 0.4, 0.8].map((b) => (
          <circle key={b} r={6} fill="#ff6b5e" style={{ filter: "drop-shadow(0 0 6px #ff3b30)" }}>
            <animateMotion dur="1.2s" begin={`${b}s`} repeatCount="indefinite"><mpath href={`#${id}`} /></animateMotion>
          </circle>
        ))}
      </g>
    );
  }
  const c = TONE[l.st], live = l.st === "ok" || l.st === "degraded" || l.st === "idle";
  // เครื่องที่ตั้งลดภาพเคลื่อนไหว: ไม่ตัดทิ้ง (สถานะไหล/หยุดคือข้อมูล) แต่ช้าลง 2.5 เท่า
  const dur = (l.st === "degraded" ? 7 : l.st === "idle" ? 9 : 3.2) * (still ? 2.5 : 1);
  return (
    <g>
      {/* ท่อ: ขอบเงา + ตัวท่อขาวขุ่น + แกนแสง */}
      <path d={d} stroke="rgba(15,23,42,.18)" strokeWidth={15} fill="none" strokeLinecap="round" strokeLinejoin="round" transform="translate(0 4)" />
      <path d={d} stroke="rgba(255,255,255,.9)" strokeWidth={12} fill="none" strokeLinecap="round" strokeLinejoin="round" />
      <path id={id} d={d} stroke={c} strokeWidth={live ? 4 : 3.5} fill="none" strokeLinecap="round" strokeLinejoin="round"
        strokeDasharray={live ? undefined : "9 9"} style={live ? { filter: `drop-shadow(0 0 5px ${c})` } : undefined} />
      {live && [0, 1, 2].map((i) => (
        <g key={i}>
          <g>
            <circle r={10} fill="#fff" style={{ filter: `drop-shadow(0 0 7px ${c}) drop-shadow(0 0 3px ${c})` }} />
            <path d="M -5 -5 L 0 0 L -5 5 M 1 -5 L 6 0 L 1 5" stroke={c} strokeWidth={2.8} fill="none" strokeLinecap="round" strokeLinejoin="round" />
            <animateMotion dur={`${dur}s`} begin={`${(i * dur) / 3}s`} repeatCount="indefinite" rotate="auto"><mpath href={`#${id}`} /></animateMotion>
          </g>
        </g>
      ))}
      {!live && l.brk && (
        <g transform={`translate(${l.brk[0]} ${l.brk[1]})`}>
          <circle r={15} fill="#fff" stroke={c} strokeWidth={3} />
          <path d="M -6 -6 L 6 6 M 6 -6 L -6 6" stroke={c} strokeWidth={3.5} strokeLinecap="round" />
        </g>
      )}
    </g>
  );
}

function WifiWaves({ w, still }: { w: Wifi; still: boolean }) {
  const c = TONE[w.st], ok = w.st === "ok" || w.st === "degraded";
  const ang = (Math.atan2(w.to[1] - w.from[1], w.to[0] - w.from[0]) * 180) / Math.PI;
  const len = Math.hypot(w.to[0] - w.from[0], w.to[1] - w.from[1]);
  const wd = still ? 6 : 2.4;
  // คลื่นโค้งวิ่งจากเราเตอร์ไปหาตู้ (แนวลำแสงเดียว) · หลุด = ลำแสงจาง + ✕ ที่ปลาย
  return (
    <g transform={`translate(${w.from[0]} ${w.from[1]}) rotate(${ang})`}>
      <line x1={0} y1={0} x2={len} y2={0} stroke={c} strokeOpacity={ok ? 0.18 : 0.35} strokeWidth={ok ? 26 : 3} strokeLinecap="round" strokeDasharray={ok ? undefined : "4 10"} />
      {ok && [0, 1, 2, 3].map((i) => (
        <path key={i} d="M 0 -18 Q 12 0 0 18" stroke={c} strokeWidth={4} fill="none" strokeLinecap="round" opacity={0} style={{ filter: `drop-shadow(0 0 4px ${c})` }}>
          <animateTransform attributeName="transform" type="translate" from="20 0" to={`${len - 10} 0`} dur={`${wd}s`} begin={`${(i * wd) / 4}s`} repeatCount="indefinite" />
          <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.15;.8;1" dur={`${wd}s`} begin={`${(i * wd) / 4}s`} repeatCount="indefinite" />
        </path>
      ))}
      {!ok && (
        <g transform={`translate(${len / 2} 0) rotate(${-ang})`}>
          <circle r={15} fill="#fff" stroke={c} strokeWidth={3} />
          <path d="M -6 -6 L 6 6 M 6 -6 L -6 6" stroke={c} strokeWidth={3.5} strokeLinecap="round" />
        </g>
      )}
    </g>
  );
}

function BeatFx({ b }: { b: Beat }) {
  const refs = useRef<(SVGAnimationElement | null)[]>([]);
  useEffect(() => { if (b.at) refs.current.forEach((a) => a?.beginElement()); }, [b.at]);
  const r = (i: number) => (el: SVGAnimationElement | null) => { refs.current[i] = el; };
  const id = `beat-${b.id}`;
  return (
    <g>
      {[0, 1].map((k) => (
        <circle key={k} cx={b.x} cy={b.y} r={12} fill="none" stroke="#4ade80" strokeWidth={k ? 2 : 4} opacity={0}>
          <animate ref={r(k * 2)} attributeName="r" from="12" to={k ? 90 : 60} dur={k ? "1.6s" : "1.1s"} begin="indefinite" fill="freeze" />
          <animate ref={r(k * 2 + 1)} attributeName="opacity" values={k ? ".6;0" : ".95;0"} dur={k ? "1.6s" : "1.1s"} begin="indefinite" fill="freeze" />
        </circle>
      ))}
      {b.route && <>
        <path id={id} d={rounded(b.route)} fill="none" stroke="none" />
        <g opacity={0} style={{ filter: "drop-shadow(0 0 6px #22c55e) drop-shadow(0 0 2px #fff)" }}>
          <path d="M0 5 C -7 -1 -9 -8 -3.5 -9.5 C -1.5 -10 0 -8 0 -6.5 C 0 -8 1.5 -10 3.5 -9.5 C 9 -8 7 -1 0 5 Z" fill="#fff" stroke="#22c55e" strokeWidth={2} transform="scale(1.5)" />
          <animateMotion ref={r(4)} dur="1.4s" begin="indefinite" fill="freeze" calcMode="spline" keyTimes="0;1" keySplines=".4 0 .2 1"><mpath href={`#${id}`} /></animateMotion>
          <animate ref={r(5)} attributeName="opacity" values="0;1;1;0" keyTimes="0;.1;.85;1" dur="1.4s" begin="indefinite" fill="freeze" />
        </g>
      </>}
    </g>
  );
}

export function NetworkMap({ devs, links, wifi, beats = [], pulse = {}, overlay, sel, onSel, children }:
  { devs: Dev[]; links: Link[]; wifi: Wifi[]; beats?: Beat[]; pulse?: Record<string, number>; overlay?: ReactNode; sel: string | null; onSel: (id: string | null) => void; children?: ReactNode }) {
  const still = useReducedMotion();
  const box = useRef<HTMLDivElement>(null);
  const [tilt, setTilt] = useState({ x: 0, y: 0 });
  const fine = typeof matchMedia !== "undefined" && matchMedia("(pointer: fine)").matches;
  const move = (e: React.MouseEvent) => {
    if (still || !fine || !box.current) return;
    const r = box.current.getBoundingClientRect();
    setTilt({ x: (e.clientX - r.left) / r.width - 0.5, y: (e.clientY - r.top) / r.height - 0.5 });
  };
  return (
    <section className="card overflow-hidden p-0 nm-stage" aria-label="ผังอุปกรณ์ในระบบ">
      {/* nm-box = กรอบที่เห็น · nm-canvas = ภาพเต็มอัตราส่วนเดิม (จอแคบจะขยายและเลื่อนให้บ้านเต็มกรอบ ทุกชั้นขยายไปด้วยกัน) */}
      <div ref={box} className="nm-box relative w-full select-none overflow-hidden" onMouseMove={move} onMouseLeave={() => setTilt({ x: 0, y: 0 })}>
        <div className="nm-canvas">
        <div className="nm-tilt absolute inset-0" style={{ transform: `rotateX(${-tilt.y * 5}deg) rotateY(${tilt.x * 6}deg) scale(1.02)` }}>
          <img src="health/house.webp" alt="ภาพบ้านแสดงตำแหน่งกล้อง เครื่องแม่ข่าย เราเตอร์ ตู้ควบคุม ไซเรน และมือถือ" className="absolute inset-0 size-full object-cover pointer-events-none" draggable={false} />
          <svg viewBox={`0 0 ${W} ${H}`} className="absolute inset-0 size-full pointer-events-none" aria-hidden>
            {wifi.map((w, i) => <WifiWaves key={i} w={w} still={still} />)}
            {links.map((l) => <Pipe key={l.id} l={l} still={still} />)}
            {beats.map((b) => <BeatFx key={b.id} b={b} />)}
          </svg>
          {overlay}
          {/* ป้ายสถานะลอยเหนือภาพ (ชั้นหน้าสุดของมุมมอง 3D) */}
          <div className="absolute inset-0 nm-float" onClick={(e) => { if (e.target === e.currentTarget) onSel(null); }}>
            {devs.map((d) => (
              <button key={d.id} type="button" aria-label={`${d.name}: ${d.chip}`} aria-pressed={sel === d.id} data-st={d.st}
                className={`nm-badge absolute ${d.below ? "nm-below" : ""}`}
                style={{ left: `${(d.x / W) * 100}%`, top: `${(d.y / H) * 100}%` }}
                onClick={() => onSel(sel === d.id ? null : d.id)}>
                <span key={pulse[d.id] || 0} className="nm-badge-ico nm-lub" style={{ background: TONE[d.st] }}>{ICON[d.st]}</span>
                <span className="nm-badge-txt">{d.short}</span>
                <span className="nm-stem" style={{ background: TONE[d.st] }} />
              </button>
            ))}
          </div>
        </div>
        </div>
        {children}
      </div>
    </section>
  );
}
