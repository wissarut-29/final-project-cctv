/* สรุปผล 7 วัน
   ตัวเลขหลัก (การ์ดดำ + เส้นแนวโน้ม) · สัดส่วนตามระดับ (แถบแบ่งส่วน) · เหตุต่อวัน (แท่งซ้อน + ตาราง) ·
   ช่วงเวลา วัน×ชั่วโมง (ไล่สีเขียวสีเดียว) · พฤติกรรม (แท่งนอน) · การแจ้งเตือน (แถบบาง + โควตา)
   สีระดับ: --ch-amber / --ch-purple / --ch-red ซ้อนตามลำดับนี้ (ตรวจผ่าน validate_palette ทั้งธีมสว่างและมืด) */
import { useState } from "react";
import { AlertTriangle, CheckCircle2, MinusCircle, ShieldAlert, Table2, BarChart3 } from "lucide-react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { BEH, DAYS } from "../lib/labels";
import { TZ } from "../lib/time";
import { useData } from "../lib/useData";
import { useApp } from "../state";
import { Card, Loading, QuotaBar } from "../components/ui";

type K = "SUSPICIOUS" | "FAIL_SAFE" | "INTRUDER";
const ORDER: K[] = ["SUSPICIOUS", "FAIL_SAFE", "INTRUDER"]; // ล่าง → บน
const C: Record<K, string> = { SUSPICIOUS: "var(--ch-amber)", FAIL_SAFE: "var(--ch-purple)", INTRUDER: "var(--ch-red)" };
const NAME: Record<K, string> = { SUSPICIOUS: "น่าสงสัย", FAIL_SAFE: "ระบบขัดข้อง", INTRUDER: "ผู้บุกรุก" };
const HINT: Record<K, string> = { SUSPICIOUS: "วนเวียน, หมวก/ปิดหน้า", FAIL_SAFE: "กล้องหลุด/ถูกบัง", INTRUDER: "ปีน/ข้ามรั้ว" };
const FAIL_BEH = ["camera_offline", "camera_blocked", "pipeline_down", "vlm_down", "device_offline", "disk_low"];
const axis = { tickLine: false, axisLine: false, tick: { fill: "var(--muted)", fontSize: 12 } };

/* กล่อง tooltip เดียวกันทุกกราฟ */
function Tip({ title, rows }: { title: string; rows: [string, string, number | string][] }) {
  return (
    <div className="rounded-2xl border border-line bg-canvas px-3 py-2 text-[13px] shadow-lg min-w-36">
      <b className="block mb-1">{title}</b>
      {rows.map(([n, col, v]) => <div key={n} className="flex items-center gap-2"><i className="size-2.5 rounded-full" style={{ background: col }} /><span className="flex-1">{n}</span><b className="num">{v}</b></div>)}
    </div>
  );
}

/* ท่อนแท่งซ้อน: มุมโค้ง 4px เฉพาะท่อนบนสุดของแต่ละวัน · ขอบสีการ์ด 2px เป็นช่องว่างระหว่างท่อน */
function seg(key: K) {
  return (p: any) => {
    const { x, y, width: w, height: h, payload } = p;
    if (!h || h <= 0) return <g />;
    const top = [...ORDER].reverse().find((k) => payload[k] > 0) === key;
    const r = top ? Math.min(4, h, w / 2) : 0;
    const d = `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
    return <path d={d} fill={C[key]} stroke="var(--card)" strokeWidth={2} />;
  };
}

export function Summary() {
  const { S } = useApp();
  const [s] = useData(() => api("/stats/summary?days=7"));
  const [table, setTable] = useState(false);
  if (!s) return <Loading />;

  const sum = (k: K) => s.days.reduce((a: number, d: any) => a + d[k], 0);
  const tot = { SUSPICIOUS: sum("SUSPICIOUS"), FAIL_SAFE: sum("FAIL_SAFE"), INTRUDER: sum("INTRUDER") };
  const total = tot.SUSPICIOUS + tot.FAIL_SAFE + tot.INTRUDER;
  const days = s.days.map((d: any) => ({ ...d, t: d.SUSPICIOUS + d.FAIL_SAFE + d.INTRUDER,
    label: new Date(d.date + "T12:00:00+07:00").toLocaleDateString("th-TH", { timeZone: TZ, weekday: "short", day: "numeric" }) }));
  const peak = days.reduce((m: any, d: any) => (d.t > (m?.t ?? 0) ? d : m), null);
  const today = days[days.length - 1];

  const n = (st: string[]) => s.notifications.filter((x: any) => x.channel === "line" && st.includes(x.status)).reduce((a: number, x: any) => a + x.count, 0);
  const sent = n(["sent", "dry_run"]), failed = n(["failed"]), skipped = n(["skipped"]);
  const tried = sent + failed, rate = tried ? Math.round((sent / tried) * 100) : null;

  const beh = s.behaviors.map(([b, c]: [string, number]) => {
    const k: K = ["fence_cross", "climbing"].includes(b) ? "INTRUDER" : FAIL_BEH.includes(b) ? "FAIL_SAFE" : "SUSPICIOUS";
    return { name: BEH[b] || b, c, k };
  });
  const maxHeat = Math.max(1, ...s.heat.flat());
  const hourTot = Array.from({ length: 24 }, (_, h) => s.heat.reduce((a: number, r: number[]) => a + r[h], 0));
  const busyHour = hourTot.indexOf(Math.max(...hourTot));
  const todayRow = (new Date().getDay() + 6) % 7; // heat แถว 0 = จันทร์

  return (
    <>
      {/* ตัวเลขหลัก: การ์ดดำหนึ่งใบ (hero) + 3 ช่อง */}
      <div className="grid gap-3 md:gap-4 grid-cols-2 xl:grid-cols-4">
        <section className="card !bg-solid text-solid-ink p-5 flex flex-col col-span-2 xl:col-span-1 min-h-44" aria-label={`เหตุการณ์ 7 วัน ${total} เรื่อง`}>
          <span className="text-sm opacity-70">เหตุการณ์ 7 วันที่ผ่านมา</span>
          <div className="flex items-end gap-3"><b className="text-[52px] font-semibold leading-none mt-2">{total}</b><span className="text-sm opacity-70 pb-1">เรื่อง · วันนี้ {today?.t ?? 0}</span></div>
          <div className="h-14 mt-auto -mx-1" aria-hidden>
            <ResponsiveContainer><AreaChart data={days} margin={{ top: 6, right: 6, left: 6, bottom: 2 }}>
              <Area type="monotone" dataKey="t" stroke="currentColor" strokeOpacity={0.55} strokeWidth={2} fill="currentColor" fillOpacity={0.1} isAnimationActive={false}
                dot={(p: any) => p.index === days.length - 1 ? <circle key="d" cx={p.cx} cy={p.cy} r={4.5} fill="var(--acc)" stroke="var(--solid)" strokeWidth={2} /> : <g key={p.index} />} />
            </AreaChart></ResponsiveContainer>
          </div>
        </section>
        <Stat icon={<ShieldAlert size={18} />} label="ผู้บุกรุก" value={tot.INTRUDER} sub="ปีนหรือข้ามรั้ว" col={C.INTRUDER} of={total} />
        <Stat icon={<AlertTriangle size={18} />} label="ระบบขัดข้อง" value={tot.FAIL_SAFE} sub="กล้องหลุด / ถูกบัง" col={C.FAIL_SAFE} of={total} />
        <div className="card p-4 md:p-5 flex flex-col col-span-2 xl:col-span-1">
          <span className="flex items-center gap-2 text-sm text-muted"><CheckCircle2 size={18} />ส่ง LINE สำเร็จ</span>
          <b className="text-[28px] md:text-[34px] font-semibold leading-tight mt-1">{rate == null ? "–" : `${rate}%`}</b>
          <span className="text-[13px] text-muted">{sent} จาก {tried} ข้อความ</span>
          <div className="mt-auto pt-3"><div className="h-2 rounded-full bg-acc-tint overflow-hidden"><i className="block h-full rounded-full bg-acc" style={{ width: `${rate ?? 0}%` }} /></div></div>
        </div>
      </div>

      {/* สัดส่วนตามระดับ: แถบแบ่งส่วนสูง 28px */}
      <Card title="สัดส่วนตามระดับ">
        {total ? <>
          <div className="flex gap-[2px] h-7" role="img" aria-label={ORDER.map((k) => `${NAME[k]} ${tot[k]} เรื่อง`).join(", ")}>
            {ORDER.filter((k) => tot[k]).map((k) => { const pct = Math.round((tot[k] / total) * 100); return (
              <div key={k} title={`${NAME[k]} ${tot[k]} เรื่อง (${pct}%)`} className="rounded h-full flex items-center px-2 text-[13px] font-semibold text-white min-w-1" style={{ width: `${(tot[k] / total) * 100}%`, background: C[k] }}>{pct >= 10 ? `${pct}%` : ""}</div>); })}
          </div>
          <ul className="flex flex-wrap gap-x-6 gap-y-2 mt-4">{ORDER.map((k) => (
            <li key={k} className="flex items-center gap-2 text-sm"><i className="size-3 rounded" style={{ background: C[k] }} /><span>{NAME[k]}</span><b className="num">{tot[k]}</b><span className="text-muted text-[13px]">· {HINT[k]}</span></li>))}</ul>
          <p className="text-[13px] text-muted mt-2">ระดับปกติ (ส่งของ, เดินผ่าน) บันทึกไว้ {s.normal_events} ครั้ง ไม่สร้างเรื่อง</p>
        </> : <p className="text-muted">ยังไม่มีเหตุการณ์ใน 7 วันนี้</p>}
      </Card>
      <p className="text-[13px] text-muted px-1">7 วันล่าสุด · ข้อมูลจากฐานข้อมูลจริง{S.demo ? " (มีข้อมูลสาธิตย้อนหลัง)" : ""}</p>

      <div className="grid gap-4 lg:grid-cols-5">
        {/* เหตุต่อวัน */}
        <Card title="เหตุการณ์ต่อวัน" className="lg:col-span-3"
          action={<button className="btn btn-sm" aria-pressed={table} onClick={() => setTable(!table)}>{table ? <><BarChart3 size={14} />ดูกราฟ</> : <><Table2 size={14} />ดูเป็นตาราง</>}</button>}>
          {table ? (
            <div className="overflow-x-auto"><table className="tbl"><thead><tr><th>วัน</th>{ORDER.map((k) => <th key={k} className="text-right">{NAME[k]}</th>)}<th className="text-right">รวม</th></tr></thead>
              <tbody>{days.map((d: any) => <tr key={d.date}><td>{d.label}</td>{ORDER.map((k) => <td key={k} className="num text-right">{d[k]}</td>)}<td className="num text-right font-semibold">{d.t}</td></tr>)}</tbody></table></div>
          ) : <>
            <ul className="flex flex-wrap gap-x-5 gap-y-1 mb-2 text-[13px]">{[...ORDER].reverse().map((k) => <li key={k} className="flex items-center gap-1.5"><i className="size-2.5 rounded-full" style={{ background: C[k] }} />{NAME[k]}</li>)}</ul>
            <div className="h-64" role="img" aria-label={`เหตุการณ์ต่อวัน มากสุด ${peak?.label ?? "-"} ${peak?.t ?? 0} เรื่อง`}>
              <ResponsiveContainer><BarChart data={days} margin={{ top: 22, right: 4, left: -24, bottom: 0 }} barCategoryGap="30%">
                <CartesianGrid vertical={false} stroke="var(--line)" />
                <XAxis dataKey="label" {...axis} /><YAxis allowDecimals={false} {...axis} />
                <Tooltip cursor={{ fill: "var(--card2)", radius: 8 } as any} content={({ active, payload }) => active && payload?.length
                  ? <Tip title={`${payload[0].payload.label} · ${payload[0].payload.t} เรื่อง`} rows={[...ORDER].reverse().map((k) => [NAME[k], C[k], payload[0].payload[k]])} /> : null} />
                {ORDER.map((k, i) => <Bar key={k} dataKey={k} stackId="a" maxBarSize={24} shape={seg(k)} isAnimationActive={false}>
                  {i === ORDER.length - 1 && <LabelList dataKey="t" position="top" content={(p: any) => {
                    const d = days[p.index]; if (!peak || d !== peak || !d.t) return null;
                    return <text x={p.x + p.width / 2} y={(p.y as number) - 8} textAnchor="middle" fill="var(--ink)" fontSize={12} fontWeight={600}>มากสุด {d.t}</text>; }} />}
                </Bar>)}
              </BarChart></ResponsiveContainer>
            </div>
          </>}
        </Card>

        {/* พฤติกรรม */}
        <Card title="พฤติกรรมที่พบ" className="lg:col-span-2" action={<span className="text-muted">สีตามระดับ</span>}>
          {beh.length ? (
            <ul className="flex flex-col gap-3">{beh.map((b: any) => (
              <li key={b.name} title={`${b.name} ${b.c} ครั้ง`}>
                <div className="flex items-baseline justify-between gap-2 text-sm"><span className="truncate">{b.name}</span><b className="num">{b.c}</b></div>
                <div className="mt-1 h-3.5 rounded-r bg-card2"><i className="block h-full rounded-r" style={{ width: `${Math.max(2, (b.c / beh[0].c) * 100)}%`, background: C[b.k as K] }} /></div>
              </li>))}</ul>
          ) : <p className="text-muted">ยังไม่มีข้อมูลในช่วงนี้</p>}
        </Card>

        {/* ช่วงเวลา วัน × ชั่วโมง */}
        <Card title="ช่วงเวลาที่เกิดเหตุ" className="lg:col-span-3" action={<span className="text-muted">{hourTot[busyHour] ? `ช่วงที่เกิดบ่อย ${String(busyHour).padStart(2, "0")}:00–${String(busyHour + 1).padStart(2, "0")}:00` : "วัน × ชั่วโมง"}</span>}>
          <div className="overflow-x-auto"><div className="grid min-w-[520px] gap-[3px]" style={{ gridTemplateColumns: "36px repeat(24, minmax(0,1fr))" }} role="img" aria-label="ช่วงเวลาที่เกิดเหตุการณ์ วัน × ชั่วโมง ยิ่งเขียวเข้มยิ่งเกิดบ่อย">
            {DAYS.map((d, r) => [<span key={d} className={`text-[12px] self-center ${r === todayRow ? "font-semibold text-ink" : "text-muted"}`}>{d}</span>, ...s.heat[r].map((v: number, h: number) => (
              <i key={`${r}-${h}`} title={`${d} ${String(h).padStart(2, "0")}:00 · ${v} เรื่อง`} className="aspect-square rounded-[5px]"
                style={{ background: v ? `color-mix(in srgb, var(--acc) ${Math.round(22 + 78 * (v / maxHeat))}%, var(--card2))` : "var(--card2)" }} />))])}
            <span />{Array.from({ length: 24 }, (_, h) => <span key={h} className="text-[11px] text-muted text-center">{h % 3 === 0 ? String(h).padStart(2, "0") : ""}</span>)}
          </div></div>
          <div className="flex items-center gap-2 mt-3 text-[12px] text-muted" aria-hidden>น้อย{[0, 25, 50, 75, 100].map((p) => <i key={p} className="size-3.5 rounded-[4px]" style={{ background: p ? `color-mix(in srgb, var(--acc) ${22 + 0.78 * p}%, var(--card2))` : "var(--card2)" }} />)}มาก · สูงสุด {maxHeat} เรื่อง/ชม.</div>
        </Card>

        {/* การแจ้งเตือน */}
        <Card title="การแจ้งเตือนที่ส่งออก" className="lg:col-span-2">
          {sent + failed + skipped ? <div className="flex gap-[2px] h-2" role="img" aria-label={`ส่งแล้ว ${sent} ไม่สำเร็จ ${failed} ไม่ได้ส่ง ${skipped}`}>
            {([[sent, "bg-acc"], [failed, "bg-red"], [skipped, "bg-grey"]] as const).filter(([v]) => v).map(([v, c]) => <i key={c} className={`rounded-full ${c}`} style={{ width: `${(v / (sent + failed + skipped)) * 100}%` }} />)}
          </div> : null}
          <ul className="flex flex-col gap-2 my-4">
            <li className="row-item"><CheckCircle2 size={18} className="text-acc" /><span className="flex-1">ส่งแล้ว / จำลองการส่ง</span><b className="num">{sent}</b></li>
            <li className="row-item"><AlertTriangle size={18} className="text-red" /><span className="flex-1">ส่งไม่สำเร็จ</span><b className="num">{failed}</b></li>
            <li className="row-item"><MinusCircle size={18} className="text-muted" /><span className="flex-1">ไม่ได้ส่ง (ตามเงื่อนไข)</span><b className="num">{skipped}</b></li>
          </ul>
          <QuotaBar used={s.line_quota.used} limit={s.line_quota.limit} />
        </Card>
      </div>
    </>
  );
}

function Stat({ icon, label, value, sub, col, of }: { icon: React.ReactNode; label: string; value: number; sub: string; col: string; of: number }) {
  const pct = of ? (value / of) * 100 : 0;
  return (
    <div className="card p-4 md:p-5 flex flex-col">
      <span className="flex items-center gap-2 text-sm text-muted"><span style={{ color: col }}>{icon}</span>{label}</span>
      <b className="text-[28px] md:text-[34px] font-semibold leading-tight mt-1">{value}</b>
      <span className="text-[13px] text-muted">{sub} · {Math.round(pct)}% ของทั้งหมด</span>
      <div className="mt-auto pt-3"><div className="h-2 rounded-full bg-card2 overflow-hidden"><i className="block h-full rounded-full" style={{ width: `${pct}%`, background: col }} /></div></div>
    </div>
  );
}
