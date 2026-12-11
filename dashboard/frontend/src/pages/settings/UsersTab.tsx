/* ผู้ใช้ (เจ้าของบ้าน): รายชื่อ · เปิด/ปิดบัญชี (PIN) · เพิ่มสมาชิก/ผู้ชม (PIN ของเจ้าของบ้าน) */
import { Lock } from "lucide-react";
import { api } from "../../lib/api";
import { useData } from "../../lib/useData";
import { useApp } from "../../state";
import { Card, Loading, Switch } from "../../components/ui";

const R: Record<string, string> = { owner: "เจ้าของ", member: "สมาชิก", viewer: "ผู้ชม (เห็นเฉพาะฉากทดสอบ)" };
export function UsersTab() {
  const { me, pin, toast } = useApp();
  const [users, reload] = useData(async () => (await api("/users")).items as any[], [], false);
  if (me?.role !== "owner") return <p className="text-muted">เฉพาะเจ้าของบ้าน</p>;
  if (!users) return <Loading />;
  const submit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault(); const f = new FormData(e.currentTarget), form = e.currentTarget;
    const body = { display_name: f.get("name"), username: f.get("user"), role: f.get("role"), password: f.get("pass"), new_pin: f.get("pin") || null };
    pin("เพิ่มผู้ใช้", "ยืนยันด้วย PIN ของคุณ", async (p) => { await api("/users", { method: "POST", body: { ...body, pin: p } }); await reload(); form.reset(); toast({ app: "sys", title: "เพิ่มผู้ใช้แล้ว", body: String(body.display_name) }); });
  };
  return (
    <div className="flex flex-col gap-4">
      <Card title="ผู้ใช้" action={<span className="text-muted">{users.length} บัญชี</span>}>
        <ul className="flex flex-col gap-2">{users.map((u) => (
          <li key={u.id} className="row-item flex-wrap">
            <span className="size-10 rounded-full bg-solid text-solid-ink grid place-items-center font-semibold">{u.display_name.slice(0, 1)}</span>
            <span className="flex-1 min-w-[160px]"><b className="block">{u.display_name}</b><span className="text-[13px] text-muted">{u.username} · {R[u.role]} · PIN {u.has_pin ? "ตั้งแล้ว" : "–"}</span></span>
            <Switch checked={u.active} disabled={u.id === me.id} label={`เปิดใช้ ${u.username}`} onChange={(on) => pin(on ? "เปิดใช้บัญชี" : "ปิดบัญชี", "การจัดการผู้ใช้ต้องใส่ PIN", async (p) => { await api(`/users/${u.id}`, { method: "PUT", body: { active: on, pin: p } }); await reload(); })} />
          </li>))}</ul>
      </Card>
      <Card title="เพิ่มผู้ใช้">
        <form className="grid gap-4 md:grid-cols-2" onSubmit={submit}>
          <label className="flex flex-col gap-1.5"><span className="label">ชื่อที่แสดง</span><input name="name" className="input" required maxLength={64} /></label>
          <label className="flex flex-col gap-1.5"><span className="label">ชื่อผู้ใช้ (a-z, 0-9)</span><input name="user" className="input" required pattern="[a-z0-9_.]{3,32}" autoComplete="off" /></label>
          <label className="flex flex-col gap-1.5"><span className="label">บทบาท</span><select name="role" className="input"><option value="member">สมาชิก (เปลี่ยนโหมด/ปิดไซเรนได้ด้วย PIN)</option><option value="viewer">ผู้ชม (ดูได้อย่างเดียว)</option></select></label>
          <label className="flex flex-col gap-1.5"><span className="label">รหัสผ่าน (อย่างน้อย 10 ตัว)</span><input name="pass" className="input" type="password" minLength={10} required autoComplete="new-password" /></label>
          <label className="flex flex-col gap-1.5"><span className="label">PIN ของสมาชิก (6 หลัก ห้ามเลขเรียงหรือซ้ำ)</span><input name="pin" className="input num" inputMode="numeric" pattern="\d{6}" maxLength={6} autoComplete="off" /></label>
          <div className="md:col-span-2"><button className="btn btn-solid"><Lock size={16} />เพิ่มผู้ใช้ (ใส่ PIN ของคุณ)</button></div>
        </form>
      </Card>
    </div>
  );
}
