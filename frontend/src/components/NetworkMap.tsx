/* ผังระบบบนภาพบ้าน: เส้นเชื่อมเคลื่อนไหวตามสถานะจริง + ชี้/แตะอุปกรณ์เพื่อดูรายละเอียด
   พิกัดทั้งหมดอิงภาพ health/house.webp ขนาด 1672×941 */
import { useState, type ReactNode } from "react";

export type St = "ok" | "degraded" | "down" | "unknown" | "idle";
export type Dev = { id: string; name: string; img: string; x: number; y: number; st: St; chip: string; lines: ReactNode[] };
export type Link = { d: string; st: St; kind: "cable" | "wifi" | "power"; active?: boolean };

const W = 1672, H = 941;
const TONE: Record<St, string> = { ok: "var(--acc)", degraded: "#d48806", down: "#d92d20", unknown: "#98a2b3", idle: "#98a2b3" };
const CHIP: Record<St, string> = { ok: "bg-acc-tint text-acc", degraded: "bg-amber-tint text-amber", down: "bg-red-tint text-red", unknown: "bg-grey-tint text-grey", idle: "bg-grey-tint text-grey" };

function Wire({ l }: { l: Link }) {
  if (l.kind === "power") {
    // สายไฟ 12V: เส้นดำ/แดงจริง ไม่เรืองแสง · มีจุดแดงวิ่งเฉพาะตอนไซเรนดัง
    return (
      <g>
        <path d={l.d} stroke="#1f2328" strokeWidth={5} fill="none" strokeLinecap="round" />
        <path d={l.d} stroke="#d92d20" strokeWidth={2.5} fill="none" strokeLinecap="round" transform="translate(3 -2)" />
        {l.active && <path d={l.d} className="nm-flow nm-fast" stroke="#ff4d3d" strokeWidth={8} fill="none" strokeLinecap="round" strokeDasharray="2 22" />}
      </g>
    );
  }
  const c = TONE[l.st];
  const broken = l.st === "down" || l.st === "unknown";
  const dash = l.kind === "wifi" ? "1 14" : "2 26";
  return (
    <g>
      <path d={l.d} stroke={c} strokeOpacity={broken ? 0.18 : 0.22} strokeWidth={14} fill="none" strokeLinecap="round" className={broken ? "" : "nm-glow"} />
      <path d={l.d} stroke={c} strokeWidth={l.kind === "wifi" ? 2 : 3.5} fill="none" strokeLinecap="round"
        strokeDasharray={broken ? "10 10" : l.kind === "wifi" ? "6 10" : undefined} strokeOpacity={broken ? 0.85 : 0.9} />
      {!broken && <path d={l.d} className={`nm-flow ${l.st === "degraded" ? "nm-slow" : ""}`} stroke="#fff" strokeWidth={8} fill="none" strokeLinecap="round" strokeDasharray={dash} style={{ filter: `drop-shadow(0 0 6px ${c})` }} />}
    </g>
  );
}

function Detail({ d }: { d: Dev }) {
  return (
    <div className="flex gap-3 items-start">
      <img src={d.img} alt="" className={`size-14 object-contain shrink-0 ${d.st === "down" ? "grayscale opacity-60" : ""}`} />
      <div className="min-w-0 flex flex-col gap-1">
        <div className="flex items-center gap-2 flex-wrap"><b>{d.name}</b><span className={`chip ${CHIP[d.st]}`}>{d.chip}</span></div>
        {d.lines.map((t, i) => <span key={i} className="text-[13px] text-muted num">{t}</span>)}
      </div>
    </div>
  );
}

export function NetworkMap({ devs, links, overlay, children }: { devs: Dev[]; links: Link[]; overlay?: ReactNode; children?: ReactNode }) {
  const [sel, setSel] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const cur = devs.find((d) => d.id === (hover ?? sel));
  return (
    <section className="card overflow-hidden p-0" aria-label="ผังอุปกรณ์ในระบบ">
      <div className="relative w-full select-none" style={{ aspectRatio: `${W}/${H}` }} onClick={(e) => { if (e.target === e.currentTarget) setSel(null); }}>
        <img src="health/house.webp" alt="ภาพบ้านแสดงตำแหน่งกล้อง เครื่องแม่ข่าย เราเตอร์ ตู้ควบคุม ไซเรน และมือถือ" className="absolute inset-0 size-full object-cover pointer-events-none" />
        <svg viewBox={`0 0 ${W} ${H}`} className="absolute inset-0 size-full pointer-events-none" aria-hidden>
          {links.map((l, i) => <Wire key={i} l={l} />)}
        </svg>
        {overlay}
        {devs.map((d) => (
          <button key={d.id} type="button" aria-label={`${d.name}: ${d.chip}`} aria-pressed={sel === d.id}
            className="nm-spot absolute -translate-x-1/2 -translate-y-1/2" data-st={d.st}
            style={{ left: `${(d.x / W) * 100}%`, top: `${(d.y / H) * 100}%` }}
            onMouseEnter={() => setHover(d.id)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(d.id)} onBlur={() => setHover(null)}
            onClick={() => setSel(sel === d.id ? null : d.id)}>
            <span className="nm-dot" style={{ background: TONE[d.st] }} />
          </button>
        ))}
        {cur && (
          <div role="status" className="hidden sm:block absolute z-10 w-[280px] rounded-2xl bg-canvas/95 backdrop-blur shadow-lg border border-line p-3 pointer-events-none"
            style={cur.x > W * 0.55
              ? { right: `${100 - (cur.x / W) * 100 + 2}%`, top: `${Math.min(Math.max((cur.y / H) * 100 - 6, 2), 70)}%` }
              : { left: `${(cur.x / W) * 100 + 2}%`, top: `${Math.min(Math.max((cur.y / H) * 100 - 6, 2), 70)}%` }}>
            <Detail d={cur} />
          </div>
        )}
        {children}
      </div>
      {/* จอเล็ก: แสดงรายละเอียดใต้ภาพแทนป้ายลอย */}
      <div className="sm:hidden p-4 border-t border-line">{cur ? <Detail d={cur} /> : <span className="text-[13px] text-muted">แตะจุดบนอุปกรณ์เพื่อดูสถานะ</span>}</div>
    </section>
  );
}
