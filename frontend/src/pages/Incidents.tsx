/* เหตุการณ์: ตัวเลข 4 ช่อง · ตัวกรอง · รายการซ้าย + ตัวอย่างขวา · ตารางพับเก็บ (ผลตรวจของเจ้าของบ้าน) */
import { useState } from "react";
import { api } from "../lib/api";
import { REASON, SRC, ST, VERDICT, title } from "../lib/labels";
import { fDay, fHM, fT } from "../lib/time";
import { useData } from "../lib/useData";
import { useApp } from "../state";
import { CameraFeed } from "../components/CameraFeed";
import { Card, Empty, LevelChip, StatusText, Tile, Tiles } from "../components/ui";

const F0 = { level: "", status: "", days: 7 };
export function Incidents() {
  const { me, config, showErr } = useApp();
  const [f, setF] = useState(F0);
  const [selId, setSelId] = useState<number | null>(null);
  const [list] = useData(async () => (await api(`/incidents?days=${f.days}${f.level ? `&level=${f.level}` : ""}${f.status ? `&status=${f.status}` : ""}`)).items as any[], [f]);
  const pickId = list ? (list.find((i) => i.id === selId) || list.find((i) => i.status === "open") || list[0])?.id : null;
  const [sel, reloadSel] = useData(async () => (pickId ? api(`/incidents/${pickId}`) : null), [pickId]);
  const canAct = me?.role !== "viewer";
  const front = config?.cameras.find((c) => c.key === "front");
  const fb = (key: keyof typeof F0, val: any, label: string) => (
    <button key={label} type="button" aria-pressed={String(f[key]) === String(val)} onClick={() => setF({ ...f, [key]: val })}
      className={`min-h-10 rounded-full px-4 text-sm cursor-pointer ${String(f[key]) === String(val) ? "bg-solid text-solid-ink" : "bg-canvas border border-line"}`}>{label}</button>
  );
  const L = list || [];
  const vlmEv = sel && [...(sel.events || [])].reverse().find((e: any) => e.vlm_text);
  const tone = (lv: string) => (lv === "INTRUDER" ? "bg-red-tint" : "bg-canvas");
  return (
    <>
      <Tiles>
        <Tile label="เหตุการณ์ตามตัวกรอง" value={L.length} sub={f.days === 1 ? "วันนี้" : `${f.days} วัน`} />
        <Tile label="ยังไม่ปิด" value={L.filter((i) => i.status !== "closed").length} sub="ต้องตรวจสอบ" tone={L.some((i) => i.status === "open" && i.level === "INTRUDER") ? "red" : ""} />
        <Tile label="ผู้บุกรุก" value={L.filter((i) => i.level === "INTRUDER").length} sub="ปีนหรือข้ามรั้ว" />
        <Tile label="ระบบขัดข้อง" value={L.filter((i) => i.level === "FAIL_SAFE").length} sub="กล้องหลุด / ถูกบัง" />
      </Tiles>
      <div className="card p-3 flex flex-wrap gap-2" role="toolbar" aria-label="ตัวกรอง">
        {fb("level", "", "ทุกระดับ")}{fb("level", "SUSPICIOUS", "น่าสงสัย")}{fb("level", "INTRUDER", "ผู้บุกรุก")}{fb("level", "FAIL_SAFE", "ระบบขัดข้อง")}
        <i className="w-px bg-line mx-1" />{fb("status", "", "ทุกสถานะ")}{fb("status", "open", "ยังไม่ปิด")}{fb("status", "closed", "ปิดแล้ว")}
        <i className="w-px bg-line mx-1" />{fb("days", 1, "วันนี้")}{fb("days", 7, "7 วัน")}{fb("days", 30, "30 วัน")}
      </div>
      {list && !L.length ? <Card><Empty art="assets/empty-safe.webp">ไม่มีเหตุการณ์ตามตัวกรองนี้</Empty></Card> : (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] items-start">
          <section className="card p-3" aria-label="รายการเหตุการณ์">
            <ul className="flex flex-col gap-2 max-h-[680px] overflow-auto">
              {L.map((i) => (
                <li key={i.id}><a href={`#/incidents/${i.id}`} onClick={(e) => { if (innerWidth > 1024) { e.preventDefault(); setSelId(i.id); } }}
                  className={`flex items-center gap-3 rounded-2xl px-4 py-3 no-underline ${tone(i.level)} ${sel?.id === i.id ? "ring-2 ring-solid" : ""}`}>
                  <span className="flex-1 min-w-0"><b className="block">{title(i)}</b><span className="text-[13px] text-muted">{fDay(i.started_at)} {fHM(i.started_at)} · {ST[i.status]}{i.is_test ? " · ทดสอบ" : ""}</span></span>
                  <LevelChip level={i.level} /></a></li>))}
            </ul>
          </section>
          <section className="card p-5 hidden lg:block sticky top-4" aria-label="ตัวอย่างเหตุการณ์">
            {sel ? <>
              <div className="flex items-center gap-2 mb-3"><h2 className="text-[18px] font-semibold flex-1">{title(sel)}</h2><LevelChip level={sel.level} /></div>
              {sel.camera_id && sel.level !== "FAIL_SAFE" ? <CameraFeed cam={front} o={{ still: true, rounded: "rounded-3xl", det: false, at: sel.started_at, box: sel.bbox ? { bbox: sel.bbox, level: sel.level === "INTRUDER" ? "INTRUDER" : "SUSPICIOUS" } : null }} />
                : <div className="rounded-3xl bg-canvas p-6 flex items-center gap-4"><img src={sel.behavior === "camera_blocked" ? "assets/empty-camera-obstructed.webp" : "assets/empty-camera-offline.webp"} alt="" className="w-24" /><b>{sel.level === "FAIL_SAFE" ? "เหตุจากระบบ ไม่มีภาพ" : "ไม่มีภาพยืนยัน"}</b></div>}
              <p className="text-[13px] text-muted mt-3">{fDay(sel.started_at)} {fT(sel.started_at)} · {SRC[sel.source] || sel.source} · {ST[sel.status]} · {sel.event_count} เหตุย่อย{sel.is_test ? " · ฉากทดสอบ" : ""}</p>
              <div className="rounded-2xl bg-canvas p-4 mt-3"><b>คำอธิบายจาก VLM</b><p className={`mt-1 leading-7 ${vlmEv ? "" : "text-muted"}`}>{vlmEv ? vlmEv.vlm_text : "ไม่มีผล VLM ในเหตุนี้"}</p></div>
              <div className="flex flex-wrap gap-2 mt-4">
                {canAct && sel.status === "open" && <button className="btn btn-solid" onClick={() => api(`/incidents/${sel.id}/ack`, { method: "POST", body: {} }).then(reloadSel).catch(showErr)}>รับทราบเหตุการณ์</button>}
                <a className="btn" href={`#/incidents/${sel.id}`}>ดูหลักฐานและไทม์ไลน์</a>
              </div>
            </> : <p className="text-muted">เลือกเหตุการณ์ทางซ้ายเพื่อดูรายละเอียด</p>}
          </section>
        </div>
      )}
      {!!L.length && (
        <details className="card">
          <summary className="cursor-pointer px-5 py-4 font-semibold">ดูแบบตาราง · ผลตรวจของเจ้าของบ้าน</summary>
          <div className="overflow-x-auto px-3 pb-4"><table className="tbl">
            <thead><tr><th>เรื่อง</th><th>ระดับ</th><th>เริ่ม</th><th>เหตุย่อย</th><th>สถานะ</th><th>ผลตรวจของเจ้าของบ้าน</th></tr></thead>
            <tbody>{L.map((i) => <tr key={i.id}>
              <td><a href={`#/incidents/${i.id}`} className="font-medium">{title(i)}</a><div className="text-[12px] text-muted">#{i.id}{i.is_test ? " · ฉากทดสอบ" : ""}</div></td>
              <td><LevelChip level={i.level} /></td><td className="num whitespace-nowrap">{fDay(i.started_at)}<br /><span className="text-muted">{fT(i.started_at)}</span></td>
              <td className="num">{i.event_count}</td><td><StatusText s={i.status} /></td>
              <td>{i.verdict ? VERDICT[i.verdict] + (i.verdict_reason ? ` · ${REASON[i.verdict_reason]}` : "") : i.resolution === "known_person" ? "ผู้อยู่อาศัย" : <span className="text-muted">รอติดป้าย</span>}</td></tr>)}</tbody>
          </table><p className="text-[13px] text-muted px-3 pt-3">แสดง {L.length} เรื่อง · เหตุระดับปกติไม่สร้างเรื่องในรายการนี้ (นับไว้ในหน้าสรุปผล)</p></div>
        </details>
      )}
    </>
  );
}
