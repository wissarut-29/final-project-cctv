/* ตัวแก้รั้วเสมือนและพื้นที่บนภาพกล้อง (พิกัด 0..1 บน viewBox 1600×900)
   กดปุ่มเพื่อเพิ่ม · ลากในพื้นที่เพื่อย้าย · ลากจุดขาวเพื่อปรับรูปร่าง · คลิกจุดกลางเส้นเพื่อเพิ่มจุด · Delete ลบ · ลูกศรเลื่อน (Shift ไกลขึ้น) */
import { useEffect, useMemo, useRef, useState } from "react";
import { Lock, Plus, RefreshCw, Trash2, X } from "lucide-react";
import { api } from "../../lib/api";
import { MODES, ZK } from "../../lib/labels";
import { clone, load, save } from "../../lib/store";
import { useApp } from "../../state";
import { CameraFeed, P2 } from "../../components/CameraFeed";
import { Card, Switch } from "../../components/ui";

type Zone = { id: number | null; name: string; kind: string; points: number[][]; direction: string | null; dwell_sec: number | null; active_modes: string[]; enabled: boolean };
const r4 = (v: number) => Math.round(v * 10000) / 10000;
const DIR: Record<string, string> = { in: "ข้ามเข้า", out: "ข้ามออก", both: "ข้ามทั้งสองทาง" };

function arrows(z: Zone) {
  const p = z.points, k = Math.max(0, Math.floor((p.length - 1) / 2)), a = p[k], b = p[k + 1] || p[k];
  const mx = ((a[0] + b[0]) / 2) * 1600, my = ((a[1] + b[1]) / 2) * 900;
  let dx = (b[0] - a[0]) * 1600, dy = (b[1] - a[1]) * 900; const len = Math.hypot(dx, dy) || 1; dx /= len; dy /= len;
  const nx = -dy, ny = dx; // ด้าน "ในบ้าน" = ด้านขวาของทิศที่วาดเส้น
  const one = (s: number, key: string) => { const ex = mx + nx * 70 * s, ey = my + ny * 70 * s, hx = nx * 22 * s, hy = ny * 22 * s;
    return <g key={key}><line x1={mx} y1={my} x2={ex} y2={ey} stroke="#3DBE83" strokeWidth="5" /><polygon points={`${ex + hx},${ey + hy} ${ex - hy * 0.8},${ey + hx * 0.8} ${ex + hy * 0.8},${ey - hx * 0.8}`} fill="#3DBE83" /></g>; };
  return z.direction === "both" ? [one(1, "a"), one(-1, "b")] : [one(z.direction === "out" ? -1 : 1, "a")];
}

export function ZonesTab() {
  const { config, me, pin, reloadConfig, toast } = useApp();
  const ed = me?.role === "owner";
  const [camId, setCamId] = useState<number>(() => load("zedCam", config!.cameras[0]?.id));
  const cam = config!.cameras.find((c) => c.id === camId) || config!.cameras[0];
  const [zones, setZones] = useState<Zone[]>(() => clone(cam?.zones || []));
  const [sel, setSel] = useState<number | null>(zones.length ? 0 : null);
  const [vsel, setVsel] = useState<number | null>(null);
  const [dirty, setDirty] = useState(false);
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<{ kind: "v" | "move"; i: number; start?: number[]; orig?: number[][]; moved?: boolean } | null>(null);
  const reset = (c = cam) => { setZones(clone(c?.zones || [])); setSel((c?.zones || []).length ? 0 : null); setVsel(null); setDirty(false); };
  useEffect(() => { reset(cam); /* เปลี่ยนกล้อง/ค่าตั้งใหม่ */ }, [cam?.id, config?.version]); // eslint-disable-line react-hooks/exhaustive-deps
  const z = sel != null ? zones[sel] : null;
  const upd = (fn: (zs: Zone[]) => void) => { setZones((zs) => { const c = clone(zs); fn(c); return c; }); setDirty(true); };
  const rel = (e: { clientX: number; clientY: number }) => { const r = svg.current!.getBoundingClientRect(); return [r4(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width))), r4(Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)))]; };

  const add = (k: string) => {
    const n = zones.filter((x) => x.kind === k).length, o = (n % 5) * 0.04;
    const points = (k === "fence_line" ? [[0.3, 0.5], [0.7, 0.5]] : [[0.35, 0.3], [0.65, 0.3], [0.65, 0.62], [0.35, 0.62]]).map(([x, y]) => [r4(x + o), r4(y + o)]);
    upd((zs) => zs.push({ id: null, name: `${ZK[k].th} ${n + 1}`, kind: k, points, direction: k === "fence_line" ? "in" : null, dwell_sec: null, active_modes: k === "watch" ? ["away"] : ["home", "away"], enabled: true }));
    setSel(zones.length); setVsel(null);
  };
  const delZone = () => { if (sel == null) return; upd((zs) => zs.splice(sel, 1)); setSel(null); setVsel(null); };
  const delVertex = () => { if (!z || vsel == null || z.points.length <= ZK[z.kind].min) return; upd((zs) => zs[sel!].points.splice(vsel, 1)); setVsel(null); };

  const onDown = (e: React.PointerEvent) => {
    const t = (e.target as Element).closest("[data-vi],[data-mi],[data-zi]") as HTMLElement | null; const p = rel(e);
    if (!ed) { if (t?.dataset.zi != null) setSel(+t.dataset.zi); return; }
    if (t?.dataset.vi != null) { setVsel(+t.dataset.vi); drag.current = { kind: "v", i: +t.dataset.vi }; svg.current!.setPointerCapture(e.pointerId); }
    else if (t?.dataset.mi != null) { const i = +t.dataset.mi; upd((zs) => zs[sel!].points.splice(i + 1, 0, p)); setVsel(i + 1); drag.current = { kind: "v", i: i + 1 }; svg.current!.setPointerCapture(e.pointerId); }
    else if (t?.dataset.zi != null) { const i = +t.dataset.zi; setSel(i); setVsel(null); drag.current = { kind: "move", i, start: p, orig: clone(zones[i].points), moved: false }; svg.current!.setPointerCapture(e.pointerId); }
    else { setSel(null); setVsel(null); }
  };
  const onMove = (e: React.PointerEvent) => {
    const d = drag.current; if (!d) return; const p = rel(e);
    if (d.kind === "move") {
      const xs = d.orig!.map((q) => q[0]), ys = d.orig!.map((q) => q[1]);
      const dx = Math.min(1 - Math.max(...xs), Math.max(-Math.min(...xs), p[0] - d.start![0])), dy = Math.min(1 - Math.max(...ys), Math.max(-Math.min(...ys), p[1] - d.start![1]));
      if (!d.moved && Math.hypot(dx, dy) < 0.004) return; d.moved = true;
      upd((zs) => { zs[d.i].points = d.orig!.map(([x, y]) => [r4(x + dx), r4(y + dy)]); });
    } else upd((zs) => { zs[sel!].points[d.i] = p; });
  };
  const onUp = () => { drag.current = null; };

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest?.("input,select,textarea") || document.querySelector("[role=dialog]") || sel == null) return;
      if ((e.key === "Delete" || e.key === "Backspace") && ed) { e.preventDefault(); vsel != null ? delVertex() : delZone(); }
      else if (e.key === "Escape") { setSel(null); setVsel(null); }
      else if (e.key.startsWith("Arrow") && ed) {
        e.preventDefault();
        const st = e.shiftKey ? 0.02 : 0.004, dx = e.key === "ArrowLeft" ? -st : e.key === "ArrowRight" ? st : 0, dy = e.key === "ArrowUp" ? -st : e.key === "ArrowDown" ? st : 0;
        upd((zs) => { const zz = zs[sel], pts = vsel != null ? [zz.points[vsel]] : zz.points;
          const cx = Math.min(1 - Math.max(...pts.map((q) => q[0])), Math.max(-Math.min(...pts.map((q) => q[0])), dx)), cy = Math.min(1 - Math.max(...pts.map((q) => q[1])), Math.max(-Math.min(...pts.map((q) => q[1])), dy));
          pts.forEach((q) => { q[0] = r4(q[0] + cx); q[1] = r4(q[1] + cy); }); });
      }
    };
    addEventListener("keydown", k, true); return () => removeEventListener("keydown", k, true);
  });

  const shapes = useMemo(() => zones.map((zz, i) => {
    if (zz.enabled === false && i !== sel) return null;
    const pts = zz.points.map(P2).join(" "), op = zz.enabled === false ? 0.35 : 1, selected = i === sel;
    const label = <text x={zz.points[0][0] * 1600 + 8} y={zz.points[0][1] * 900 - 14} fill="#fff" fontSize="30" fontFamily="IBM Plex Sans Thai" paintOrder="stroke" stroke="rgba(0,0,0,.55)" strokeWidth="6">{zz.name}</text>;
    if (zz.kind === "fence_line") return <g key={i} data-zi={i} opacity={op} style={{ cursor: ed ? "move" : "pointer" }}><polyline points={pts} fill="none" stroke="transparent" strokeWidth="40" /><polyline points={pts} fill="none" stroke="#3DBE83" strokeWidth={selected ? 9 : 6} strokeDasharray="20 12" />{arrows(zz)}{label}</g>;
    const st = { watch: { fill: "rgba(244,183,64,.18)", stroke: "#F4B740", dash: undefined }, ignore: { fill: "rgba(200,210,205,.18)", stroke: "#C9D3CE", dash: "10 10" }, privacy_mask: { fill: "rgba(10,14,12,.88)", stroke: "#fff", dash: "8 8" } }[zz.kind as "watch"];
    return <g key={i} data-zi={i} opacity={op} style={{ cursor: ed ? "move" : "pointer" }}><polygon points={pts} fill={st.fill} stroke={st.stroke} strokeWidth={selected ? 7 : 4} strokeDasharray={st.dash} />{label}</g>;
  }), [zones, sel, ed]);

  const saveAll = () => pin("บันทึกพื้นที่", "การแก้รั้วเสมือนและพื้นที่ต้องใส่ PIN · ตัวตรวจจับจะโหลดฉบับใหม่ทันที", async (p) => {
    const r = await api(`/cameras/${cam.id}/zones`, { method: "PUT", body: { zones, pin: p } });
    await reloadConfig(); setDirty(false); toast({ app: "sys", title: "บันทึกพื้นที่แล้ว", body: `ตัวตรวจจับใช้ฉบับที่ ${r.version}` });
  });

  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] items-start">
      <section className="card p-4 flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {config!.cameras.length > 1 ? <select className="input min-h-10 w-auto" value={cam.id} aria-label="เลือกกล้อง" onChange={(e) => {
            if (dirty && !confirm("พื้นที่ของกล้องนี้ยังไม่ได้บันทึก ทิ้งการแก้แล้วเปลี่ยนกล้อง?")) return; setCamId(+e.target.value); save("zedCam", +e.target.value); }}>
            {config!.cameras.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select> : <h2 className="font-semibold">{cam.name}</h2>}
          <div className="ml-auto flex flex-wrap gap-2">{Object.entries(ZK).map(([k, v]) => <button key={k} className="btn btn-sm" disabled={!ed} onClick={() => add(k)}><Plus size={14} />{v.th}</button>)}</div>
        </div>
        <div className="relative rounded-3xl overflow-hidden select-none touch-none">
          <CameraFeed cam={cam} o={{ det: false, still: true }} />
          <svg ref={svg} viewBox="0 0 1600 900" preserveAspectRatio="none" className="absolute inset-0 w-full h-full z-30" role="application" aria-label="พื้นที่บนภาพกล้อง ลากเพื่อย้ายหรือปรับรูปร่าง"
            onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}>
            {shapes}
            {z && ed && <>
              {z.points.slice(0, z.kind === "fence_line" ? -1 : undefined).map((a, i) => { const b = z.points[(i + 1) % z.points.length];
                return <circle key={`m${i}`} data-mi={i} cx={((a[0] + b[0]) / 2) * 1600} cy={((a[1] + b[1]) / 2) * 900} r="11" fill="#13794b" stroke="#fff" strokeWidth="3" style={{ cursor: "copy" }} />; })}
              {z.points.map((q, i) => <rect key={`v${i}`} data-vi={i} x={q[0] * 1600 - 15} y={q[1] * 900 - 15} width="30" height="30" rx="8" fill={i === vsel ? "#F4B740" : "#fff"} stroke="#13794b" strokeWidth="5" style={{ cursor: "grab" }} />)}
            </>}
          </svg>
          {z && ed && !drag.current && (() => { const xs = z.points.map((q) => q[0]), ys = z.points.map((q) => q[1]); const cx = (Math.min(...xs) + Math.max(...xs)) / 2, top = Math.min(...ys), below = top < 0.16;
            return <div className="absolute z-40 -translate-x-1/2 flex items-center gap-1 rounded-full bg-canvas p-1 shadow-xl border border-line" style={{ left: `${Math.min(88, Math.max(12, cx * 100))}%`, top: `${(below ? Math.max(...ys) : top) * 100}%`, transform: `translate(-50%, ${below ? "16px" : "calc(-100% - 16px)"})` }} role="toolbar" aria-label={`จัดการ ${z.name}`}>
              <span className="px-2 text-[13px] font-medium">{z.name}</span>
              {z.kind === "fence_line" && <button className="btn btn-sm" onClick={() => upd((zs) => zs[sel!].points.reverse())}><RefreshCw size={14} />สลับด้าน</button>}
              {vsel != null && z.points.length > ZK[z.kind].min && <button className="btn btn-sm" onClick={delVertex}><X size={14} />ลบจุด</button>}
              <button className="btn btn-sm btn-danger" onClick={delZone}><Trash2 size={14} />ลบ</button></div>; })()}
        </div>
        <p className="text-[13px] text-muted">กดปุ่มด้านบนเพื่อเพิ่ม แล้ว<b>ลากในพื้นที่</b>เพื่อย้าย · ลากจุดสีขาวเพื่อปรับรูปร่าง · คลิกจุดเล็กกลางเส้นเพื่อเพิ่มจุด · กด Delete เพื่อลบ · ปุ่มลูกศรเลื่อนทีละนิด (Shift เลื่อนไกลขึ้น)</p>
      </section>
      <div className="flex flex-col gap-4">
        <Card title="พื้นที่ของกล้องนี้" action={<span className="text-muted">{zones.length} พื้นที่</span>}>
          {zones.length ? <ul className="flex flex-col gap-2">{zones.map((x, i) => (
            <li key={i}><button className={`row-item w-full text-left cursor-pointer ${i === sel ? "ring-2 ring-solid" : ""}`} onClick={() => { setSel(i); setVsel(null); }}>
              <i className="size-3 rounded-sm shrink-0" style={{ background: ZK[x.kind].color }} />
              <span className="flex-1"><b className="block">{x.name}</b><span className="text-[13px] text-muted">{ZK[x.kind].th}{x.kind === "fence_line" ? ` · ${DIR[x.direction || "in"]}` : ""}{x.kind === "watch" ? ` · วนเวียนเกิน ${x.dwell_sec || config!.detection.dwell_sec_default} วินาที` : ""}</span></span>
              <span className="text-[12px] text-muted">{x.enabled === false ? "ปิดอยู่" : x.kind === "privacy_mask" ? "ทุกโหมด" : x.active_modes.map((m) => MODES[m]?.th).join(", ")}</span></button></li>))}</ul>
            : <p className="text-muted">ยังไม่มีพื้นที่ · กดปุ่มด้านบนภาพเพื่อเพิ่ม</p>}
        </Card>
        {z && <Card title={ZK[z.kind].th}>
          <div className="flex flex-col gap-4">
            <label className="flex flex-col gap-1.5"><span className="label">ชื่อ</span><input className="input" value={z.name} maxLength={64} disabled={!ed} onChange={(e) => upd((zs) => { zs[sel!].name = e.target.value; })} /></label>
            {z.kind === "fence_line" && <div><span className="label">ทิศที่ถือว่าบุกรุก (ลูกศรบนภาพ)</span><div className="flex flex-wrap gap-2 mt-2">
              {[["in", "ข้ามเข้าในบ้าน"], ["out", "ข้ามออก"], ["both", "ทั้งสองทาง"]].map(([k, v]) => <button key={k} disabled={!ed} aria-pressed={(z.direction || "in") === k} onClick={() => upd((zs) => { zs[sel!].direction = k; })} className={`min-h-9 rounded-full px-4 text-sm cursor-pointer ${(z.direction || "in") === k ? "bg-solid text-solid-ink" : "bg-canvas border border-line"}`}>{v}</button>)}</div></div>}
            {z.kind === "watch" && <label className="flex flex-col gap-1.5"><span className="label">ยืนวนเวียนเกินกี่วินาทีจึงน่าสงสัย</span>
              <input className="input num" type="number" min={5} max={600} placeholder={`ใช้ค่ากลาง ${config!.detection.dwell_sec_default}`} value={z.dwell_sec ?? ""} disabled={!ed}
                onChange={(e) => upd((zs) => { zs[sel!].dwell_sec = e.target.value ? Math.max(5, Math.min(600, +e.target.value)) : null; })} /></label>}
            <div><span className="label">ใช้ในโหมด</span>{z.kind === "privacy_mask" ? <p className="text-sm text-muted">มีผลทุกโหมด · AI มองไม่เห็นพื้นที่นี้ · ไม่บังภาพสดในแดชบอร์ดและแท็บกล้อง</p> : <div className="flex gap-2 mt-2">
              {Object.entries(MODES).map(([k, v]) => <button key={k} disabled={!ed} aria-pressed={z.active_modes.includes(k)} onClick={() => upd((zs) => { const a = zs[sel!].active_modes; zs[sel!].active_modes = a.includes(k) ? a.filter((x) => x !== k) : [...a, k]; })}
                className={`min-h-9 rounded-full px-4 text-sm cursor-pointer ${z.active_modes.includes(k) ? "bg-solid text-solid-ink" : "bg-canvas border border-line"}`}>{v.th}</button>)}</div>}</div>
            <div className="flex items-center justify-between"><b>เปิดใช้พื้นที่นี้</b><Switch checked={z.enabled !== false} disabled={!ed} label="เปิดใช้พื้นที่นี้" onChange={(v) => upd((zs) => { zs[sel!].enabled = v; })} /></div>
            <p className="text-[12px] text-muted break-all num">{z.points.map((p) => `(${p[0].toFixed(2)}, ${p[1].toFixed(2)})`).join(" ")}</p>
          </div>
        </Card>}
        <div className="card p-5 flex flex-col gap-3">
          <span className={`text-sm ${dirty ? "text-amber font-semibold" : "text-muted"}`}>{dirty ? "ยังไม่ได้บันทึก" : `ตัวตรวจจับใช้พื้นที่ฉบับที่ ${config!.version}`}</span>
          <div className="flex gap-2"><button className="btn flex-1" disabled={!dirty} onClick={() => reset()}>ยกเลิกการแก้</button><button className="btn btn-solid flex-1" disabled={!ed || !dirty} onClick={saveAll}><Lock size={16} />บันทึก (ใส่ PIN)</button></div>
        </div>
      </div>
    </div>
  );
}
