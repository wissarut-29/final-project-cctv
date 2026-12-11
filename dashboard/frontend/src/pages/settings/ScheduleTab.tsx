/* ตารางโหมด (แบบเทอร์โมสตัท): เปลี่ยนเฉพาะตอนถึงเวลาเริ่ม · บันทึกต้องใส่ PIN */
import { useEffect, useState } from "react";
import { Lock, Plus, Trash2 } from "lucide-react";
import { api } from "../../lib/api";
import { DAYS, MODES } from "../../lib/labels";
import { clone } from "../../lib/store";
import { fDay, fHM } from "../../lib/time";
import { useData } from "../../lib/useData";
import { useApp } from "../../state";
import { Card, Loading, Note, Switch } from "../../components/ui";

type Rule = { mode: string; days: number[]; start: string; enabled: boolean };
function modeAt(rules: Rule[], d: number, h: number) {
  for (let back = 0; back < 7 * 24; back++) {
    const t = d * 24 + h - back, dd = ((Math.floor(t / 24) % 7) + 7) % 7, hh = ((t % 24) + 24) % 24;
    const r = rules.filter((x) => x.enabled && x.days.includes(dd) && +x.start.slice(0, 2) === hh).sort((a, b) => b.start.localeCompare(a.start))[0];
    if (r) return r.mode;
  }
  return null;
}

export function ScheduleTab() {
  const { me, pin, toast } = useApp();
  const own = me?.role === "owner";
  const [sched, , setSched] = useData(() => api("/schedules"), [], false);
  const [draft, setDraft] = useState<Rule[] | null>(null);
  useEffect(() => { if (sched) setDraft(clone(sched.rules)); }, [sched]);
  if (!sched || !draft) return <Loading />;
  const changed = JSON.stringify(draft) !== JSON.stringify(sched.rules);
  const upd = (i: number, f: Partial<Rule>) => setDraft(draft.map((r, k) => (k === i ? { ...r, ...f } : r)));
  const save = () => {
    if (draft.some((r) => !r.days.length)) return toast({ app: "sys", title: "บันทึกไม่ได้", body: "ทุกกฎต้องเลือกอย่างน้อย 1 วัน" });
    pin("บันทึกตารางโหมด", "ตารางที่เปลี่ยนเป็นอยู่บ้านเองได้ถือเป็นการลดการป้องกัน ต้องใส่ PIN", async (p) => { setSched(await api("/schedules", { method: "PUT", body: { rules: draft, pin: p } })); toast({ app: "sys", title: "บันทึกตารางโหมดแล้ว" }); });
  };
  return (
    <div className="flex flex-col gap-4">
      <Card title="ภาพรวมสัปดาห์" action={<span className="text-muted">{sched.next ? `รอบถัดไป ${fDay(sched.next.at)} ${fHM(sched.next.at)} → ${MODES[sched.next.mode]?.th}` : "ไม่มีรอบที่ตั้งไว้"}</span>}>
        <div className="overflow-x-auto"><div className="grid min-w-[560px] gap-[3px]" style={{ gridTemplateColumns: "36px repeat(24, minmax(0,1fr))" }}>
          <span />{Array.from({ length: 24 }, (_, h) => <span key={h} className="text-[11px] text-muted text-center">{h % 3 === 0 ? String(h).padStart(2, "0") : ""}</span>)}
          {DAYS.map((d, k) => [<span key={d} className="text-[12px] text-muted self-center">{d}</span>, ...Array.from({ length: 24 }, (_, h) => { const m = modeAt(draft, k, h);
            return <i key={`${k}-${h}`} title={`${d} ${h}:00 ${m ? MODES[m]?.th : ""}`} className={`h-6 rounded-md ${m === "away" ? "bg-solid" : "bg-card2 border border-line"}`} />; })])}
        </div></div>
        <div className="flex gap-4 mt-3 text-[13px]"><span className="flex items-center gap-2"><i className="size-3 rounded bg-solid" />ไม่อยู่บ้าน</span><span className="flex items-center gap-2"><i className="size-3 rounded bg-card2 border border-line" />อยู่บ้าน</span></div>
        <div className="mt-3"><Note>เปลี่ยนโหมดเฉพาะตอนถึงเวลาเริ่ม ถ้าเปลี่ยนเองระหว่างช่วง โหมดที่ตั้งเองจะอยู่จนถึงรอบเปลี่ยนถัดไป</Note></div>
      </Card>
      <Card title="กฎเปลี่ยนโหมด" action={own ? <button className="btn btn-sm" onClick={() => setDraft([...draft, { mode: "away", days: [0, 1, 2, 3, 4, 5, 6], start: "22:00", enabled: true }])}><Plus size={14} />เพิ่มกฎ</button> : null}>
        {draft.length ? <div className="flex flex-col gap-2">{draft.map((r, i) => (
          <div key={i} className="row-item flex-wrap">
            <input className="input num w-32" type="time" value={r.start} disabled={!own} aria-label="เวลาเริ่ม" onChange={(e) => upd(i, { start: e.target.value })} />
            <select className="input w-40" value={r.mode} disabled={!own} aria-label="โหมด" onChange={(e) => upd(i, { mode: e.target.value })}>{Object.entries(MODES).map(([k, v]) => <option key={k} value={k}>{v.th}</option>)}</select>
            <div className="flex flex-wrap gap-1">{DAYS.map((d, k) => <button key={d} disabled={!own} aria-pressed={r.days.includes(k)} onClick={() => upd(i, { days: r.days.includes(k) ? r.days.filter((x) => x !== k) : [...r.days, k].sort() })}
              className={`size-9 rounded-full text-[13px] cursor-pointer ${r.days.includes(k) ? "bg-solid text-solid-ink" : "bg-card border border-line"}`}>{d}</button>)}</div>
            <div className="ml-auto flex items-center gap-2"><Switch checked={r.enabled} disabled={!own} label="เปิดใช้กฎนี้" onChange={(v) => upd(i, { enabled: v })} />
              {own && <button className="size-10 grid place-items-center rounded-full cursor-pointer hover:bg-card" aria-label="ลบกฎ" onClick={() => setDraft(draft.filter((_, k) => k !== i))}><Trash2 size={16} /></button>}</div>
          </div>))}</div> : <p className="text-muted">ยังไม่มีกฎ · โหมดจะเปลี่ยนเฉพาะเมื่อกดเอง</p>}
        {own && <div className="flex gap-2 mt-4"><button className="btn" disabled={!changed} onClick={() => setDraft(clone(sched.rules))}>ยกเลิกการแก้</button><button className="btn btn-solid" disabled={!changed} onClick={save}><Lock size={16} />บันทึก (ใส่ PIN)</button></div>}
      </Card>
    </div>
  );
}
