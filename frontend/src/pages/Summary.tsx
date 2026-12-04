/* สรุปผล 7 วัน: ตัวเลข · เหตุตามระดับ · เหตุต่อวัน (Recharts แท่งซ้อน) · ช่วงเวลา วัน×ชั่วโมง · พฤติกรรม · การแจ้งเตือน */
import { Bar, BarChart, CartesianGrid, Cell, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { BEH, LV, DAYS } from "../lib/labels";
import { TZ } from "../lib/time";
import { useData } from "../lib/useData";
import { useApp } from "../state";
import { Card, LevelChip, Loading, QuotaBar, Tile, Tiles } from "../components/ui";

const tip = { contentStyle: { borderRadius: 16, border: "1px solid var(--line)", background: "var(--canvas)", color: "var(--ink)" }, cursor: { fill: "var(--card2)" } };
const axis = { tickLine: false, axisLine: false, tick: { fill: "var(--muted)", fontSize: 12 } };

export function Summary() {
  const { S } = useApp();
  const [s] = useData(() => api("/stats/summary?days=7"));
  if (!s) return <Loading />;
  const sum = (k: string) => s.days.reduce((a: number, d: any) => a + d[k], 0);
  const total = sum("SUSPICIOUS") + sum("INTRUDER") + sum("FAIL_SAFE");
  const n = (st: string[]) => s.notifications.filter((x: any) => x.channel === "line" && st.includes(x.status)).reduce((a: number, x: any) => a + x.count, 0);
  const sent = n(["sent", "dry_run"]), tried = sent + n(["failed"]);
  const days = s.days.map((d: any) => ({ ...d, label: new Date(d.date + "T12:00:00+07:00").toLocaleDateString("th-TH", { timeZone: TZ, weekday: "short", day: "numeric" }) }));
  const beh = s.behaviors.map(([b, c]: [string, number]) => ({ name: BEH[b] || b, c, col: ["fence_cross", "climbing"].includes(b) ? "var(--red)" : ["camera_offline", "camera_blocked", "pipeline_down", "vlm_down", "device_offline", "disk_low"].includes(b) ? "var(--purple)" : "var(--amber)" }));
  const maxHeat = Math.max(1, ...s.heat.flat());
  return (
    <>
      <Tiles>
        <Tile label="เหตุการณ์ทั้งหมด" value={total} sub="7 วันที่ผ่านมา" />
        <Tile label="ผู้บุกรุก" value={sum("INTRUDER")} sub="ปีนหรือข้ามรั้ว" tone={sum("INTRUDER") ? "red" : ""} />
        <Tile label="ส่ง LINE สำเร็จ" value={tried ? `${Math.round((sent / tried) * 100)}%` : "–"} sub={`${sent} จาก ${tried} ข้อความ`} />
        <Tile label="ระบบขัดข้อง" value={sum("FAIL_SAFE")} sub="กล้องหลุด / ถูกบัง" tone={sum("FAIL_SAFE") ? "purple" : ""} />
      </Tiles>
      <Card title="เหตุการณ์ตามระดับ" action={<span className="text-muted">ระดับปกติบันทึกไว้ {s.normal_events} ครั้ง ไม่สร้างเรื่อง</span>}>
        <ul className="flex flex-col gap-2">{([["SUSPICIOUS", "น่าสงสัย · วนเวียน, หมวก/ปิดหน้า"], ["INTRUDER", "ผู้บุกรุก · ปีน/ข้ามรั้ว"], ["FAIL_SAFE", "ระบบขัดข้อง · กล้องหลุด/ถูกบัง"]] as const).map(([k, t]) => (
          <li key={k} className="row-item justify-between"><span>{t}</span><LevelChip level={k} text={String(sum(k))} /></li>))}</ul>
      </Card>
      <p className="text-[13px] text-muted px-1">7 วันล่าสุด · ข้อมูลจากฐานข้อมูลจริง{S.demo ? " (มีข้อมูลสาธิตย้อนหลัง)" : ""}</p>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="เหตุการณ์ต่อวัน" action={<span className="text-muted">รวม {total} เรื่อง</span>}>
          <div className="h-64"><ResponsiveContainer><BarChart data={days} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--line)" /><XAxis dataKey="label" {...axis} /><YAxis allowDecimals={false} {...axis} /><Tooltip {...tip} />
            <Legend formatter={(v) => LV[v as "INTRUDER"]?.th || v} wrapperStyle={{ fontSize: 13 }} />
            <Bar dataKey="SUSPICIOUS" stackId="a" fill="var(--amber)" name="SUSPICIOUS" />
            <Bar dataKey="INTRUDER" stackId="a" fill="var(--red)" name="INTRUDER" />
            <Bar dataKey="FAIL_SAFE" stackId="a" fill="var(--purple)" name="FAIL_SAFE" radius={[8, 8, 0, 0]} />
          </BarChart></ResponsiveContainer></div>
        </Card>
        <Card title="ช่วงเวลาที่เกิดเหตุ" action={<span className="text-muted">วัน × ชั่วโมง</span>}>
          <div className="overflow-x-auto"><div className="grid min-w-[520px] gap-[3px]" style={{ gridTemplateColumns: "36px repeat(24, minmax(0,1fr))" }} role="img" aria-label="ช่วงเวลาที่เกิดเหตุการณ์ วัน × ชั่วโมง">
            {DAYS.map((d, r) => [<span key={d} className="text-[12px] text-muted self-center">{d}</span>, ...s.heat[r].map((v: number, h: number) => (
              <i key={`${r}-${h}`} title={`${d} ${h}:00 · ${v} เรื่อง`} className="aspect-square rounded-md" style={{ background: v ? `color-mix(in srgb, var(--solid) ${Math.round((0.25 + 0.65 * (v / maxHeat)) * 100)}%, var(--card2))` : "var(--card2)" }} />))])}
            <span />{Array.from({ length: 24 }, (_, h) => <span key={h} className="text-[11px] text-muted text-center">{h % 3 === 0 ? String(h).padStart(2, "0") : ""}</span>)}
          </div></div>
        </Card>
        <Card title="พฤติกรรมที่พบ">
          {beh.length ? <div style={{ height: Math.max(120, beh.length * 40) }}><ResponsiveContainer><BarChart data={beh} layout="vertical" margin={{ left: 20, right: 24 }}>
            <XAxis type="number" hide allowDecimals={false} /><YAxis type="category" dataKey="name" width={220} {...axis} tick={{ fill: "var(--ink)", fontSize: 13 }} /><Tooltip {...tip} formatter={(v) => [`${v} ครั้ง`, ""]} />
            <Bar dataKey="c" radius={[0, 10, 10, 0]} label={{ position: "right", fill: "var(--muted)", fontSize: 12 }}>{beh.map((b: any, k: number) => <Cell key={k} fill={b.col} />)}</Bar>
          </BarChart></ResponsiveContainer></div> : <p className="text-muted">ยังไม่มีข้อมูลในช่วงนี้</p>}
        </Card>
        <Card title="การแจ้งเตือนที่ส่งออก">
          <ul className="flex flex-col gap-2 mb-4">
            <li className="row-item justify-between"><span>LINE ส่งแล้ว / จำลองการส่ง</span><b className="num text-acc">{sent}</b></li>
            <li className="row-item justify-between"><span>LINE ส่งไม่สำเร็จ</span><b className="num text-red">{n(["failed"])}</b></li>
            <li className="row-item justify-between"><span>ไม่ได้ส่ง (ตามเงื่อนไข)</span><b className="num text-muted">{n(["skipped"])}</b></li>
          </ul>
          <QuotaBar used={s.line_quota.used} limit={s.line_quota.limit} />
        </Card>
      </div>
    </>
  );
}
