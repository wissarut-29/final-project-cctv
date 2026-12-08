/* ตั้งค่า: เมนูแบ่งกลุ่มตามงาน (แถบเม็ดยาแบบภาพอ้างอิง) + แท็บ · เจ้าของบ้านแก้ได้ สมาชิกดูได้อย่างเดียว (ยกเว้นการแจ้งเตือนบนเครื่องนี้) */
import { Bell, Clock, Database, Eye, Lock, Radio, Settings as Cog, Spline, Users, Video } from "lucide-react";
import { useApp } from "../../state";
import { ZonesTab } from "./ZonesTab";
import { CamerasTab } from "./CamerasTab";
import { DetectionTab } from "./DetectionTab";
import { ScheduleTab } from "./ScheduleTab";
import { Esp32Tab } from "./Esp32Tab";
import { NotifyTab } from "./NotifyTab";
import { DataTab } from "./DataTab";
import { SystemTab } from "./SystemTab";
import { UsersTab } from "./UsersTab";

const SNAV: [string, [string, string, typeof Bell, boolean?][]][] = [
  ["การเฝ้าระวัง", [["zones", "รั้วเสมือนและพื้นที่", Spline], ["cameras", "กล้อง", Video], ["detection", "การตรวจจับ", Eye], ["schedule", "ตารางโหมด", Clock]]],
  ["อุปกรณ์และการแจ้งเตือน", [["esp32", "ตู้ควบคุม ESP32", Radio], ["notify", "การแจ้งเตือน", Bell]]],
  ["ระบบ", [["data", "ข้อมูลและการเก็บ", Database, true], ["system", "ระบบและบันทึก", Cog, true], ["users", "ผู้ใช้", Users, true]]],
];
const KEYS = SNAV.flatMap(([, it]) => it.map(([k]) => k));

export function Settings({ tab }: { tab: string }) {
  const { me, config } = useApp();
  const t = KEYS.includes(tab) ? tab : "zones";
  const owner = me?.role === "owner";
  const body = !config ? null : ({ zones: ZonesTab, cameras: CamerasTab, detection: DetectionTab, schedule: ScheduleTab, esp32: Esp32Tab, notify: NotifyTab, data: DataTab, system: SystemTab, users: UsersTab } as const)[t as "zones"];
  const Body = body;
  return (
    <>
      <nav className="card p-2 flex flex-wrap gap-1" aria-label="หมวดการตั้งค่า">
        {SNAV.map(([g, items], gi) => {
          const vis = items.filter(([, , , o]) => !o || owner);
          return vis.length ? <div key={g} role="group" aria-label={g} className={`flex flex-wrap gap-1 ${gi ? "lg:border-l lg:border-line lg:pl-1" : ""}`}>
            {vis.map(([k, v, Ic]) => <a key={k} href={`#/settings/${k}`} aria-current={t === k ? "page" : undefined}
              className={`flex items-center gap-2 rounded-full px-4 min-h-10 text-sm no-underline ${t === k ? "bg-solid text-solid-ink" : "text-ink hover:bg-canvas"}`}><Ic size={16} />{v}</a>)}
          </div> : null;
        })}
      </nav>
      {!owner && t !== "notify" && <p className="flex items-center gap-2 text-sm text-muted"><Lock size={14} />ดูได้อย่างเดียว · แก้ไขได้เฉพาะเจ้าของบ้าน</p>}
      {Body && <Body />}
    </>
  );
}
