/* รายละเอียดเหตุการณ์: ภาพหลักฐาน, ไทม์ไลน์, ผล VLM, กฎที่ใช้ตัดสิน, สิ่งที่ระบบทำ, ติดป้ายผลตรวจ */
import { ArrowLeft, Check, X } from "lucide-react";
import { api } from "../lib/api";
import { BEH, LV, REASON, VERDICT, title, type Level } from "../lib/labels";
import { fT } from "../lib/time";
import { useData } from "../lib/useData";
import { useApp } from "../state";
import { CameraFeed } from "../components/CameraFeed";
import { Card, Loading, LevelChip, Note, StatusText } from "../components/ui";

export function IncidentDetail({ id }: { id: number }) {
  const { me, config, showErr } = useApp();
  const [i, reload, setI] = useData(() => api(`/incidents/${id}`), [id]);
  if (!i) return <Loading />;
  const evs: any[] = i.events || [];
  const vlmEv = [...evs].reverse().find((e) => e.vlm_text);
  const ruleEv = [...evs].reverse().find((e) => e.policy_rule && e.level === i.level) || [...evs].reverse().find((e) => e.policy_rule);
  const canAct = me?.role !== "viewer";
  // ack/resolve/feedback ตอบกลับแค่ส่วนหัวเหตุการณ์ (ไม่มี events/alarms/notifications) → ผสานกับของเดิม ห้ามแทนทั้งก้อน ไม่งั้นหน้าพัง
  const act = (path: string, body: any = {}) => api(path, { method: "POST", body }).then((r: any) => setI((p: any) => ({ ...p, ...r }))).then(reload).catch(showErr);
  const blocked = i.behavior === "camera_blocked" || evs.some((e) => e.behavior === "camera_blocked");
  const ALARM: Record<string, (a: any) => string> = {
    siren_on: () => "ไซเรนภายนอกเปิด", siren_off: (a) => (a.source === "user" ? "ปิดไซเรนโดยผู้ใช้ (ใส่ PIN)" : a.source === "local" ? "ปิดไซเรนด้วยปุ่มในตู้ควบคุม" : "ไซเรนดับเอง/ปิดโดยระบบ"), light_on: () => "เปิดไฟ LED ในตัวกล้อง",
    siren_pending: () => "เริ่มนับถอยหลังไซเรน 30 วินาที", vlm_timeout: () => "VLM ไม่ตอบในเวลาที่กำหนด",
    siren_noack: () => "ตู้ควบคุมไม่ตอบคำสั่งไซเรน (ส่งซ้ำครบแล้ว)",
    siren_cancel: (a) => (a.source === "vlm" ? "ยกเลิกไซเรน: VLM ว่าไม่ใช่การบุกรุก" : a.source === "mode" ? "ยกเลิกไซเรน: เปลี่ยนเป็นโหมดอยู่บ้าน" : "ยกเลิกไซเรนโดยผู้ใช้ (ใส่ PIN)"),
  };
  const acts = [
    ...i.alarms.map((a: any) => [a.action === "siren_on" ? "var(--red)" : a.action === "light_on" ? "var(--amber)" : "var(--grey)", ALARM[a.action]?.(a) || a.action, a.at]),
    ...i.notifications.map((n: any) => [n.status === "failed" ? "var(--red)" : n.status === "skipped" ? "var(--grey)" : "var(--acc)",
      `LINE · ${n.status === "skipped" ? "ไม่ส่ง: " + (n.error || "") : n.status === "sent" ? `ส่งถึง ${n.recipients} คน` : n.status === "dry_run" ? "จำลองการส่ง (ยังไม่ใส่ token)" : "ส่งไม่สำเร็จ: " + (n.error || "")}${n.latency_ms != null ? ` · ${(n.latency_ms / 1000).toFixed(1)} วินาทีหลังตรวจพบ` : ""}`, n.sent_at]),
  ].sort((a, b) => Date.parse(a[2]) - Date.parse(b[2]));
  const front = config?.cameras.find((c) => c.key === "front");
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <a href="#/incidents" className="btn btn-sm"><ArrowLeft size={16} />เหตุการณ์ทั้งหมด</a>
        <LevelChip level={i.level} /><StatusText s={i.status} /><span className="text-[13px] text-muted">#{i.id}</span>{i.is_test && <span className="chip bg-grey-tint text-grey">ฉากทดสอบ</span>}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-[24px] font-semibold flex-1 min-w-[240px]">{title(i)}</h2>
        {canAct && i.status === "open" && <button className="btn btn-solid" onClick={() => act(`/incidents/${i.id}/ack`)}><Check size={16} />รับทราบ</button>}
        {canAct && i.status !== "closed" && <button className="btn" onClick={() => act(`/incidents/${i.id}/resolve`)}>ปิดเรื่อง</button>}
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] items-start">
        <div className="flex flex-col gap-4">
          <section className="card overflow-hidden">
            {i.clips?.length ? <video src={i.clips[0].url} poster={i.clips[0].poster} controls playsInline preload="metadata" className="w-full block bg-black" />
              : i.snapshots?.length ? <a href={i.snapshots[i.snapshots.length - 1].url} target="_blank" rel="noreferrer"><img src={i.snapshots[i.snapshots.length - 1].url} alt="ภาพเหตุการณ์จากกล้อง" className="w-full block" /></a>
              : blocked ? <div className="flex items-center gap-4 p-6"><img src="assets/empty-camera-obstructed.webp" alt="" className="w-32" /><div><b>มีสิ่งบดบังหน้ากล้อง</b><p className="text-sm text-muted">ระบบตรวจพบภาพมืดหรือภาพเปลี่ยนแปลงน้อยผิดปกติ</p></div></div>
              : i.camera_id && i.level !== "FAIL_SAFE" ? <CameraFeed cam={front} o={{ still: true, det: false, at: [...evs].reverse().find((e) => e.bbox)?.ts || i.started_at, box: i.bbox ? { bbox: i.bbox, level: i.level === "INTRUDER" ? "INTRUDER" : "SUSPICIOUS", confidence: evs.find((e) => e.bbox)?.confidence } : null }} />
              : <div className="flex items-center gap-4 p-6"><img src="assets/empty-camera-offline.webp" alt="" className="w-32" /><div><b>{i.level === "FAIL_SAFE" ? "เหตุจากระบบ ไม่มีภาพ" : "ไม่มีภาพยืนยัน"}</b><p className="text-sm text-muted">{i.level === "FAIL_SAFE" ? "ดูรายละเอียดในหน้าสุขภาพระบบ" : "เหตุนี้ไม่มีภาพจากกล้องให้แสดง"}</p></div></div>}
            <p className="px-5 py-3 text-[13px] text-muted">{i.clips?.length ? "คลิปก่อนเหตุ 10 วินาที และหลังเหตุ 10 วินาที" : i.snapshots?.length ? `ภาพจากโมเดลขณะเกิดเหตุ (มีกรอบตรวจจับ) · ${i.snapshots.length} ภาพ · กดเพื่อดูขนาดเต็ม` : blocked ? "ภาพประกอบสถานะกล้องขณะระบบตรวจพบสิ่งบดบัง" : i.camera_id ? "ภาพหลักฐานและคลิปจะมาจาก pipeline เมื่อต่อกล้องจริง (ตอนนี้เป็นภาพตัวอย่าง + กรอบตรวจจับจริงจาก event)" : "ไม่มีกล้องที่จุดนี้"}</p>
          </section>
          <Card title="ไทม์ไลน์" action={<span className="text-muted">{evs.length} เหตุย่อย</span>}>
            <ol className="relative flex flex-col gap-1">
              {evs.map((e) => (
                <li key={e.id} className="grid grid-cols-[72px_14px_1fr] gap-3 items-start py-2">
                  <time className="num text-[13px] text-muted pt-0.5">{fT(e.ts)}</time><span className="size-3 rounded-full mt-1.5" style={{ background: LV[e.level as Level]?.dot }} />
                  <div><b>{BEH[e.behavior] || e.behavior}</b><div className="text-[13px] text-muted">{[e.confidence != null ? `ความมั่นใจ ${e.confidence.toFixed(2)}` : "", e.track_id != null ? `track ${e.track_id}` : "", e.vlm_latency_ms ? `VLM ${(e.vlm_latency_ms / 1000).toFixed(1)} วินาที` : ""].filter(Boolean).join(" · ")}</div></div>
                </li>))}
            </ol>
          </Card>
        </div>
        <div className="flex flex-col gap-4">
          <Card title="ผลจากแบบจำลองภาษาภาพ" action={<span className="text-muted">Qwen3-VL-4B</span>}>
            {vlmEv ? <><p className="leading-7">{vlmEv.vlm_text}</p>
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 mt-3 text-sm"><dt className="text-muted">พฤติกรรม</dt><dd>{vlmEv.vlm_label || "–"}</dd><dt className="text-muted">ใช้เวลา</dt><dd>{vlmEv.vlm_latency_ms ? (vlmEv.vlm_latency_ms / 1000).toFixed(1) + " วินาที" : "–"}</dd></dl>
              <div className="mt-3"><Note>ใช้ประกอบการตัดสินเท่านั้น</Note></div></>
              : <p className="text-muted">{i.camera_id ? "ยังไม่มีผล หรือเหตุนี้ไม่ได้ส่งให้แบบจำลองวิเคราะห์" : "ไม่มีภาพจึงไม่ได้ส่งให้แบบจำลองวิเคราะห์"}</p>}
          </Card>
          {ruleEv && <Card title="ทำไมระบบตัดสินแบบนี้"><pre className="whitespace-pre-wrap rounded-2xl bg-canvas p-4 text-[13px] leading-6">{ruleEv.policy_rule}</pre></Card>}
          {!!acts.length && <Card title="สิ่งที่ระบบทำ"><ul className="flex flex-col gap-2">{acts.map((a, k) => (
            <li key={k} className="row-item"><span className="size-2.5 rounded-full shrink-0" style={{ background: a[0] }} /><span className="flex-1 text-sm">{a[1]}</span><time className="num text-[12px] text-muted">{fT(a[2])}</time></li>))}</ul></Card>}
          {canAct && <Card title="เหตุการณ์นี้เป็นเหตุจริงไหม">
            <div className="grid grid-cols-2 gap-2">
              <button className={`btn ${i.verdict === "true_positive" ? "btn-solid" : ""}`} onClick={() => act(`/incidents/${i.id}/feedback`, { verdict: "true_positive", reason: null })}><Check size={16} />เหตุจริง</button>
              <button className={`btn ${i.verdict === "false_positive" ? "btn-solid" : ""}`} onClick={() => act(`/incidents/${i.id}/feedback`, { verdict: "false_positive", reason: i.verdict_reason || null })}><X size={16} />แจ้งเตือนผิด</button>
            </div>
            <p className="text-[13px] text-muted mt-4 mb-2">ถ้าแจ้งเตือนผิด สาเหตุคือ</p>
            <div className="flex flex-wrap gap-2">{Object.entries(REASON).map(([k, v]) => (
              <button key={k} aria-pressed={i.verdict_reason === k} onClick={() => act(`/incidents/${i.id}/feedback`, { verdict: "false_positive", reason: k })}
                className={`min-h-9 rounded-full px-4 text-sm cursor-pointer ${i.verdict_reason === k ? "bg-solid text-solid-ink" : "bg-canvas border border-line"}`}>{v}</button>))}</div>
            <div className="mt-4"><Note>ผลที่ติดป้ายใช้คำนวณ Precision และการแจ้งเตือนผิดต่อวันในบทที่ 4{i.verdict ? ` · ติดป้ายแล้ว: ${VERDICT[i.verdict]}${i.verdict_reason ? ` (${REASON[i.verdict_reason]})` : ""}` : ""}</Note></div>
          </Card>}
        </div>
      </div>
    </>
  );
}
