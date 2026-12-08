/* แถบด้านบน: สถานะระบบ, การเชื่อมต่อ, รอบโควตา LINE, นาฬิกา, ธีม, การแจ้งเตือน, เมนูผู้ใช้
   ทุกค่ามาจากข้อมูลจริง (S จาก /status และ WebSocket) · โหลดหลัง app.js (ใช้ P, S, ME, api จาก app.js) */
"use strict";
const initial = (n) => (String(n || "?").trim().replace(/^[เแโใไ]+/, "")[0] || "?").toUpperCase();

P.sun = '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>';
P.key = '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6"/><path d="m15.5 7.5 3 3L22 7l-3-3"/>';
P["chevron-down"] = '<path d="m6 9 6 6 6-6"/>';

let MENU = null, BELL = null;

function daysToQuotaReset() {
  const now = new Date(nowMs()), y = +now.toLocaleDateString("en-CA", { timeZone: TZ, year: "numeric" }), m = +now.toLocaleDateString("en-CA", { timeZone: TZ, month: "numeric" });
  const next = Date.parse(`${m === 12 ? y + 1 : y}-${String(m === 12 ? 1 : m + 1).padStart(2, "0")}-01T00:00:00+07:00`);
  return Math.max(1, Math.ceil((next - nowMs()) / 864e5));
}
function pill(cls, text, href, label) {
  const inner = `<i class="pd"></i><span>${text}</span>`;
  return href ? `<a class="tb-pill ${cls}" href="${href}" aria-label="${label || text}">${inner}</a>` : `<span class="tb-pill ${cls}" role="status">${inner}</span>`;
}
function tbPills() {
  if (!S) return "";
  const conn = isUnknown() ? (WS_OK ? pill("bad", "ข้อมูลไม่อัปเดต") : pill("warn", "กำลังเชื่อมต่อใหม่")) : pill("ok", "เชื่อมต่อแล้ว");
  // Monitoring health already has a persistent status band. Quota lives with notification settings.
  return conn;
}
function tbClock() {
  const iso = new Date(nowMs()).toISOString();
  return `<div class="tb-clock hide-m" aria-label="เวลาไทย"><time class="num" data-tb-time>${fT(iso)}</time><span data-tb-date>${new Date(nowMs()).toLocaleDateString("th-TH", { timeZone: TZ, day: "numeric", month: "long", year: "numeric" })}</span></div>`;
}
function tbMenu() {
  if (MENU === "bell") {
    const items = BELL || [];
    return `<div class="tb-menu" role="menu" aria-label="การแจ้งเตือน">
      <div class="tb-menu-h"><b>เหตุการณ์ล่าสุด</b><span class="small muted">ยังไม่ปิด ${S.open_count} เรื่อง</span></div>
      ${BELL === null ? `<div class="loading">กำลังโหลด…</div>` : items.length ? items.map((i) => `<a class="tb-item" role="menuitem" href="#/incidents/${i.id}">${lvChip(i.level)}<span><b>${esc(BEH[i.behavior] || i.behavior)}</b><br><span class="small muted">${SRC[i.source] || i.source} · ${fDay(i.started_at)} ${fHM(i.started_at)} · ${ST[i.status]}</span></span></a>`).join("") : `<div class="empty">${ic("circle-check")}วันนี้ยังไม่มีเหตุการณ์</div>`}
      <a class="tb-menu-f" href="#/incidents">ดูเหตุการณ์ทั้งหมด</a></div>`;
  }
  if (MENU === "user") {
    return `<div class="tb-menu tb-user-menu" role="menu" aria-label="เมนูผู้ใช้">
      <div class="tb-menu-h"><span class="avatar" aria-hidden="true">${esc(initial(ME.display_name))}</span><span><b>${esc(ME.display_name)}</b><br><span class="small muted">${esc(ME.username)} · ${{ owner: "เจ้าของ", member: "สมาชิก", viewer: "ผู้ชม" }[ME.role]}</span></span></div>
      ${ME.role !== "viewer" ? `<button class="tb-item" role="menuitem" type="button" data-pw>${ic("key", "sm")}เปลี่ยนรหัสผ่าน</button><button class="tb-item" role="menuitem" type="button" data-pin-change>${ic("lock", "sm")}เปลี่ยน PIN</button>` : ""}
      ${ME.role === "owner" ? `<a class="tb-item" role="menuitem" href="#/settings/users">${ic("settings", "sm")}จัดการผู้ใช้</a>` : ""}
      <button class="tb-item" role="menuitem" type="button" data-theme-toggle>${ic(THEME === "dark" ? "sun" : "moon", "sm")}${THEME === "dark" ? "ใช้ธีมสว่าง" : "ใช้ธีมมืด"}</button>
      <button class="tb-item danger-txt" role="menuitem" type="button" data-logout>${ic("log-out", "sm")}ออกจากระบบ</button></div>`;
  }
  return "";
}
function tbTools() {
  return `<div class="tools" id="tb-tools">
    <div class="tb-pills" id="tb-pills">${tbPills()}</div>
    ${tbClock()}
    <button class="iconbtn" type="button" data-theme-toggle aria-label="${THEME === "dark" ? "ใช้ธีมสว่าง" : "ใช้ธีมมืด"}">${ic(THEME === "dark" ? "sun" : "moon")}</button>
    <div class="menu-wrap"><button class="iconbtn" type="button" data-menu="bell" aria-haspopup="menu" aria-expanded="${MENU === "bell"}" aria-label="การแจ้งเตือน ยังไม่ปิด ${S.open_count} เรื่อง">${ic("bell")}${S.open_count ? `<span class="badge-n num">${S.open_count > 99 ? "99+" : S.open_count}</span>` : ""}</button>${MENU === "bell" ? tbMenu() : ""}</div>
    <div class="menu-wrap"><button class="tb-user" type="button" data-menu="user" aria-haspopup="menu" aria-expanded="${MENU === "user"}"><span class="avatar" aria-hidden="true">${esc(initial(ME.display_name))}</span><span class="hide-m"><b>${esc(ME.display_name)}</b><br><span class="small muted">${{ owner: "เจ้าของ", member: "สมาชิก", viewer: "ผู้ชม" }[ME.role]}</span></span>${ic("chevron-down", "sm")}</button>${MENU === "user" ? tbMenu() : ""}</div>
  </div>`;
}
function refreshTopbar() {
  const p = document.getElementById("tb-pills"); if (p) p.innerHTML = tbPills();
  const b = document.querySelector('[data-menu="bell"]');
  if (b && S) { const has = b.querySelector(".badge-n"); if (!!has !== !!S.open_count || (has && has.textContent !== String(S.open_count))) { const t = document.getElementById("tb-tools"); if (t) { t.outerHTML = tbTools(); bindTopbar(document); } } }
}
async function openMenu(name) {
  MENU = MENU === name ? null : name;
  if (MENU === "bell") { BELL = null; redrawTools(); try { BELL = (await api("/incidents?days=7&limit=8")).items; } catch { BELL = []; } }
  redrawTools();
}
function redrawTools() { const t = document.getElementById("tb-tools"); if (t) { t.outerHTML = tbTools(); bindTopbar(document); } }
function setTheme(t) { THEME = t; store.set("theme", t); MENU = null; render(); }
function bindTopbar(root) {
  root.querySelectorAll("[data-menu]").forEach((b) => (b.onclick = (e) => { e.stopPropagation(); openMenu(b.dataset.menu); }));
  root.querySelectorAll("[data-theme-toggle]").forEach((b) => (b.onclick = () => setTheme(THEME === "dark" ? "light" : "dark")));
  root.querySelectorAll(".tb-menu a").forEach((a) => a.addEventListener("click", () => { MENU = null; }));
  const pw = root.querySelector("[data-pw]"); if (pw) pw.onclick = () => { MENU = null; redrawTools(); passwordModal(); };
  const pc = root.querySelector("[data-pin-change]"); if (pc) pc.onclick = () => { MENU = null; redrawTools(); pinChangeModal(); };
  root.querySelectorAll(".tb-menu [data-logout]").forEach((b) => (b.onclick = async () => { MENU = null; await api("/auth/logout", { method: "POST" }).catch(() => {}); ME = null; WS?.close(); location.hash = "#/login"; render(); }));
}
document.addEventListener("click", (e) => { if (MENU && !e.target.closest(".menu-wrap")) { MENU = null; redrawTools(); } });
addEventListener("keydown", (e) => { if (MENU && e.key === "Escape") { MENU = null; redrawTools(); document.querySelector("[data-menu]")?.focus(); } });
setInterval(() => {
  if (!S) return;
  const iso = new Date(nowMs()).toISOString();
  document.querySelectorAll("[data-tb-time]").forEach((e) => (e.textContent = fT(iso)));
}, 1000);

/* เปลี่ยน PIN ตัวเอง · ใส่ PIN เดิม (ผิดนับรวมการล็อก 5 ครั้ง) · PIN ใหม่ 6 หลัก ห้ามเรียง/ซ้ำ (ตรวจซ้ำที่เซิร์ฟเวอร์) */
function pinChangeModal() {
  const m = document.getElementById("modal");
  const pinInput = (id, label, ac) => `<div class="field"><label for="${id}">${label}</label><input id="${id}" class="input num" type="password" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="${ac}" required></div>`;
  m.innerHTML = `<div class="modal-bg"><form class="modal" role="dialog" aria-modal="true" aria-labelledby="pc-h" id="pc-form">
    <h2 id="pc-h">เปลี่ยน PIN</h2>
    ${pinInput("pc-cur", "PIN เดิม", "current-password")}${pinInput("pc-new", "PIN ใหม่ (ตัวเลข 6 หลัก)", "new-password")}${pinInput("pc-new2", "ยืนยัน PIN ใหม่", "new-password")}
    <p class="err-msg" role="alert"></p>
    <p class="small muted">PIN ใช้ยืนยันก่อนเปลี่ยนเป็นโหมดอยู่บ้าน ยกเลิกหรือปิดไซเรน และแก้ค่าที่ลดการป้องกัน · ห้ามเลขเรียงหรือเลขซ้ำ · ใส่ PIN เดิมผิด 5 ครั้งจะล็อก 15 นาที</p>
    <div class="row"><button class="btn" type="button" data-pc-cancel style="flex:1">ยกเลิก</button><button class="btn primary" type="submit" style="flex:1">เปลี่ยน PIN</button></div>
  </form></div>`;
  const f = m.querySelector("#pc-form"), msg = f.querySelector(".err-msg");
  f.querySelector("#pc-cur").focus();
  f.querySelector("[data-pc-cancel]").onclick = () => (m.innerHTML = "");
  f.onsubmit = async (e) => {
    e.preventDefault();
    const cur = f.querySelector("#pc-cur").value, n1 = f.querySelector("#pc-new").value, n2 = f.querySelector("#pc-new2").value;
    if (n1 !== n2) { msg.textContent = "PIN ใหม่ทั้งสองช่องไม่ตรงกัน"; return; }
    try { await api("/auth/pin", { method: "POST", body: { current: cur, new: n1 } }); m.innerHTML = ""; toast({ app: "sys", title: "เปลี่ยน PIN แล้ว", body: "ครั้งถัดไปให้ใช้ PIN ใหม่" }); }
    catch (err) { msg.textContent = err.message; }
  };
}

function passwordModal() {
  const m = document.getElementById("modal");
  m.innerHTML = `<div class="modal-bg"><form class="modal" role="dialog" aria-modal="true" aria-labelledby="pw-h" id="pw-form">
    <h2 id="pw-h">เปลี่ยนรหัสผ่าน</h2>
    <div class="field"><label for="pw-cur">รหัสผ่านเดิม</label><input id="pw-cur" class="input" type="password" autocomplete="current-password" required></div>
    <div class="field"><label for="pw-new">รหัสผ่านใหม่ (อย่างน้อย 10 ตัว)</label><input id="pw-new" class="input" type="password" autocomplete="new-password" minlength="10" required></div>
    <div class="field"><label for="pw-new2">ยืนยันรหัสผ่านใหม่</label><input id="pw-new2" class="input" type="password" autocomplete="new-password" minlength="10" required></div>
    <p class="err-msg" role="alert"></p>
    <p class="small muted">เปลี่ยนแล้ว เครื่องอื่นที่ล็อกอินบัญชีนี้อยู่จะถูกออกจากระบบ</p>
    <div class="row"><button class="btn" type="button" data-pw-cancel style="flex:1">ยกเลิก</button><button class="btn primary" type="submit" style="flex:1">เปลี่ยนรหัสผ่าน</button></div>
  </form></div>`;
  const f = m.querySelector("#pw-form"), msg = f.querySelector(".err-msg");
  f.querySelector("#pw-cur").focus();
  f.querySelector("[data-pw-cancel]").onclick = () => (m.innerHTML = "");
  f.onsubmit = async (e) => {
    e.preventDefault();
    const cur = f.querySelector("#pw-cur").value, n1 = f.querySelector("#pw-new").value, n2 = f.querySelector("#pw-new2").value;
    if (n1 !== n2) { msg.textContent = "รหัสผ่านใหม่ทั้งสองช่องไม่ตรงกัน"; return; }
    try { await api("/auth/password", { method: "POST", body: { current: cur, new: n1 } }); m.innerHTML = ""; toast({ app: "sys", title: "เปลี่ยนรหัสผ่านแล้ว", body: "เครื่องอื่นถูกออกจากระบบแล้ว" }); }
    catch (err) { msg.textContent = err.message; }
  };
}
