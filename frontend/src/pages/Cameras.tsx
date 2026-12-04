/* กล้อง: เลือกจำนวนช่อง 1/2/4/9 และเลือกกล้องแต่ละช่อง (จำไว้ในเครื่องนี้) + การ์ดโซนตรวจจับ (ดูอย่างเดียว) */
import { useState } from "react";
import { Maximize2 } from "lucide-react";
import { MODES } from "../lib/labels";
import { load, save } from "../lib/store";
import { useApp } from "../state";
import { CameraFeed } from "../components/CameraFeed";
import { Card, Loading } from "../components/ui";

const LAYOUTS = [1, 2, 4, 9];
const KIND: Record<string, string> = { fence_line: "แนวรั้ว", watch: "พื้นที่เฝ้าระวัง", ignore: "พื้นที่ยกเว้น", privacy_mask: "บังความเป็นส่วนตัว" };

export function Cameras() {
  const { config, S, me } = useApp();
  const [n, setN] = useState<number>(() => (LAYOUTS.includes(load("layout", 4)) ? load("layout", 4) : 4));
  const [saved, setSaved] = useState<string[]>(() => load("slots", []));
  if (!config) return <Loading />;
  const cams = config.cameras.filter((c) => c.enabled);
  const byKey = (k: string) => config.cameras.find((c) => c.key === k);
  const slots = Array.from({ length: n }, (_, i) => (saved[i] && byKey(saved[i])?.enabled ? saved[i] : cams[i]?.key || ""));
  const setLayout = (k: number) => { setN(k); save("layout", k); };
  const setSlot = (i: number, key: string) => { const cur = [...slots]; cur[i] = key; setSaved(cur); save("slots", cur); };
  const online = cams.filter((c) => S?.cameras_online?.[c.key]).length;
  const zones = config.cameras.flatMap((c) => (c.zones || []).map((z: any) => ({ ...z, cam: c.name })));
  return (
    <>
      <div className="card p-3 flex flex-wrap items-center gap-3">
        <div className="seg" role="group" aria-label="จำนวนช่อง">{LAYOUTS.map((k) => <button key={k} type="button" aria-pressed={n === k} onClick={() => setLayout(k)}>{k} ช่อง</button>)}</div>
        <span className="ml-auto text-sm text-muted">ออนไลน์ {online} จาก {cams.length} กล้อง{me?.role === "owner" && <> · <a href="#/settings/cameras">จัดการกล้อง</a></>}</span>
      </div>
      <div className={`grid gap-4 ${n === 1 ? "" : n === 9 ? "md:grid-cols-3" : "md:grid-cols-2"}`}>
        {slots.map((key, i) => { const c = byKey(key); return (
          <section key={i} className="card p-3 flex flex-col gap-3" aria-label={`ช่องที่ ${i + 1}`}>
            <div className="flex items-center gap-2">
              <select className="input min-h-10 flex-1" value={key} onChange={(e) => setSlot(i, e.target.value)} aria-label={`เลือกกล้องช่องที่ ${i + 1}`}>
                <option value="">— เลือกกล้อง —</option>{cams.map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}</select>
              {c && <span className={`chip ${S?.cameras_online?.[c.key] ? "bg-acc-tint text-acc" : "bg-red-tint text-red"}`}>{S?.cameras_online?.[c.key] ? "ออนไลน์" : "ขาดการติดต่อ"}</span>}
              {c && n > 1 && <button className="size-10 grid place-items-center rounded-full bg-canvas border border-line cursor-pointer" aria-label={`ดู ${c.name} เต็มจอ`} onClick={() => { setLayout(1); setSlot(0, c.key); }}><Maximize2 size={16} /></button>}
            </div>
            <CameraFeed cam={c} o={{ rounded: "rounded-3xl" }} />
          </section>); })}
      </div>
      {!!zones.length && <Card title="โซนตรวจจับ" action={me?.role === "owner" ? <a href="#/settings/zones">แก้โซน</a> : null}>
        <ul className="flex flex-col gap-2">{zones.map((z: any) => (
          <li key={`${z.cam}-${z.id}-${z.name}`} className="row-item justify-between flex-wrap">
            <span><b>{z.name}</b><span className="text-[13px] text-muted"> · {KIND[z.kind] || z.kind} · {z.cam}{z.kind === "privacy_mask" ? " · บังตลอดเวลา" : ` · ใช้ในโหมด ${(z.active_modes || []).map((m: string) => MODES[m]?.th || m).join(", ")}`}</span></span>
            <span className={`chip ${z.enabled ? "bg-acc-tint text-acc" : "bg-grey-tint text-grey"}`}>{z.enabled ? "เปิด" : "ปิด"}</span></li>))}</ul>
      </Card>}
    </>
  );
}
