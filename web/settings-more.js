/* ตั้งค่าเพิ่มเติม: ตู้ควบคุม ESP32, ข้อมูล, ส่วนเสริมของการแจ้งเตือนและระบบ · เมนูตั้งค่าแบบแถบข้าง
   โหลดหลัง config-ui.js · ใช้ฟังก์ชันกลางจาก app.js (api, ic, esc, toast, pinModal, render, S, ME) ตอนถูกเรียกเท่านั้น */
"use strict";

let ESP = null, ESPDRAFT = null, DATA = null, RDRAFT = null, NPREFS = null, SYSCFG = null, SYSDRAFT = null;
const loadEsp = async () => { ESP = await api("/esp32"); };
const loadData = async () => { DATA = await api("/data/stats"); };
const loadNotifyPrefs = async () => { NPREFS = await api("/settings/notify_prefs"); };
const loadSysCfg = async () => { SYSCFG = await api("/settings/system"); };

/* ---------- เมนูตั้งค่า: แบ่งกลุ่มตามงาน ---------- */
const SNAV = [
  ["การเฝ้าระวัง", [["zones", "รั้วเสมือนและพื้นที่", "spline"], ["cameras", "กล้อง", "video"], ["detection", "การตรวจจับ", "eye"], ["schedule", "ตารางโหมด", "clock"]]],
  ["อุปกรณ์และการแจ้งเตือน", [["esp32", "ตู้ควบคุม ESP32", "radio"], ["notify", "การแจ้งเตือน", "bell"]]],
  ["ระบบ", [["data", "ข้อมูลและการเก็บ", "server"], ["system", "ระบบและบันทึก", "settings", "owner"], ["users", "ผู้ใช้", "log-in", "owner"]]],
];
function settingsNav(t) {
  return `<nav class="set-nav" aria-label="หมวดการตั้งค่า">${SNAV.map(([g, items]) => {
    const vis = items.filter(([, , , o]) => !o || ME.role === "owner");
    return vis.length ? `<div class="set-g" role="group" aria-label="${g}">${vis.map(([k, v, icn]) => `<a href="#/settings/${k}" ${t === k ? 'aria-current="page"' : ""}>${ic(icn, "sm")}<span>${v}</span></a>`).join("")}</div>` : "";
  }).join("")}</nav>`;
}
const SETTING_KEYS = SNAV.flatMap(([, items]) => items.map(([k]) => k));

/* ---------- ช่องกรอกตัวเลข/ข้อความ/สวิตช์ ใช้ซ้ำทุกแท็บ ---------- */
const numField = (id, label, val, min, max, unit, help, dis, step = 1) => `<div class="field"><label for="${id}">${label}${unit ? ` <span class="unit">${unit}</span>` : ""}</label>
  <input id="${id}" class="input num" type="number" min="${min}" max="${max}" step="${step}" value="${val}" data-k="${id}" ${dis}>${help ? `<span class="small muted">${help}</span>` : ""}</div>`;
const swRow = (id, title, help, on, dis) => `<div class="sw-row"><div class="txt"><b>${title}</b>${help ? `<span>${help}</span>` : ""}</div><label class="switch"><input type="checkbox" id="${id}" data-k="${id}" ${on ? "checked" : ""} ${dis} aria-label="${title}"><span></span></label></div>`;
const saveRow = (key, changed, needPin) => owner() ? `<div class="set-save"><span class="small ${changed ? "" : "muted"}" role="status">${changed ? "<b>ยังไม่ได้บันทึก</b>" : "บันทึกแล้ว"}</span>
  <button class="btn" type="button" data-reset="${key}" ${changed ? "" : "disabled"}>ยกเลิกการแก้</button>
  <button class="btn primary" type="button" data-save="${key}" ${changed ? "" : "disabled"}>${needPin ? ic("lock", "sm") : ""}บันทึก${needPin ? " (ใส่ PIN)" : ""}</button></div>` : "";
/* ผูกช่องกรอกทั้งหมดใน root ที่มี data-k เข้ากับร่าง โดยตัด prefix ออกเป็นชื่อฟิลด์ */
function bindDraft(root, prefix, draft, onChange) {
  root.querySelectorAll(`[data-k^="${prefix}"]`).forEach((el) => {
    const f = el.dataset.k.slice(prefix.length);
    const read = () => (el.type === "checkbox" ? el.checked : el.type === "number" ? (el.value === "" ? null : +el.value) : el.value.trim());
    el.oninput = el.onchange = () => { const v = read(); if (v === null) return;
      draft[f] = el.type === "number" ? Math.min(+el.max, Math.max(+el.min, v)) : v; onChange(); };
  });
}
const fUptime = (s) => (s == null ? "–" : s < 3600 ? `${Math.round(s / 60)} นาที` : s < 86400 ? `${Math.floor(s / 3600)} ชม. ${Math.round((s % 3600) / 60)} นาที` : `${Math.floor(s / 86400)} วัน ${Math.floor((s % 86400) / 3600)} ชม.`);
const fBytes = (b) => (b == null ? "–" : b < 1048576 ? `${(b / 1024).toFixed(0)} KB` : `${(b / 1048576).toFixed(1)} MB`);

/* ---------- ตู้ควบคุม ESP32 ---------- */
const ACT_TH = { siren_on: "ไซเรนเปิด", siren_off: "ไซเรนปิด", light_on: "ไฟ LED กล้องเปิด", siren_pending: "เริ่มนับถอยหลังไซเรน", siren_cancel: "ยกเลิกไซเรน", vlm_timeout: "VLM ไม่ตอบ" };
const SRC_TH2 = { policy: "ระบบตัดสิน", user: "ผู้ใช้", system: "ระบบ", test: "ทดสอบ", vlm: "VLM", mode: "เปลี่ยนโหมด" };
/* ไฟสถานะ 4 ดวงบนฝาตู้ (ตัดสิน 22 ต.ค. / 6 พ.ย.): GPIO16 ไฟเลี้ยง · 17 Wi-Fi · 18 MQTT · 32 ไซเรนทำงาน (กะพริบ) */
const ESP_LEDS = [["GPIO16", "ไฟเลี้ยง"], ["GPIO17", "Wi-Fi"], ["GPIO18", "MQTT"], ["GPIO32", "ไซเรนทำงาน"]];
function espLive() {
  const e = ESP, m = e.metrics || {}, sirenLeft = e.siren ? Math.max(0, Math.round((Date.parse(e.siren.ends_at) - nowMs()) / 1000)) : 0;
  const lightLeft = e.spotlight_until ? Math.max(0, Math.round((Date.parse(e.spotlight_until) - nowMs()) / 1000)) : 0;
  return `<div class="esp-live">
    <div class="esp-kv">
      <div><span>การเชื่อมต่อ</span><b class="${e.online ? "ok-txt" : "err-txt"}">${e.online ? "ออนไลน์" : "ขาดการติดต่อ"}</b></div>
      <div><span>ติดต่อล่าสุด</span><b class="num">${e.seen ? fT(e.seen) : "ยังไม่เคย"}</b></div>
      <div><span>สัญญาณ Wi-Fi</span><b class="num">${m.rssi != null ? `${m.rssi} dBm` : "–"}</b></div>
      <div><span>เฟิร์มแวร์</span><b>${esc(m.firmware || "–")}</b></div>
      <div><span>IP</span><b class="num">${esc(m.ip || "–")}</b></div>
      <div><span>เปิดเครื่องมาแล้ว</span><b>${fUptime(m.uptime_s)}</b></div>
    </div>
    <div class="esp-out">
      <div class="esp-o ${e.siren ? "on" : ""}">${ic("siren", "lg")}<div><b>ไซเรน</b><span>${e.siren ? `ดังอยู่ · ดับเองใน ${sirenLeft} วินาที${e.siren.test ? " (ทดสอบ)" : ""}` : "เงียบ"}</span></div></div>
      <div class="esp-o ${lightLeft ? "on warm" : ""}">${ic("eye", "lg")}<div><b>ไฟ LED ในตัวกล้อง</b><span>${lightLeft ? `เปิดอยู่ · ดับเองใน ${lightLeft} วินาที` : "ปิด"} · สั่งผ่านเครือข่าย ไม่ผ่านตู้</span></div></div>
    </div>
    <ul class="esp-sens">${ESP_LEDS.map(([pin, name], k) => { const on = k < 3 ? e.online : !!e.siren; return `<li><span class="sd ${on ? (k === 3 ? "alert" : "ok") : "idle"}"></span><b>ไฟ${name}</b><span>${on ? (k === 3 ? "กะพริบ" : "ติด") : "ดับ"}</span><span class="small muted mono">${pin}</span></li>`; }).join("")}</ul>
    <div class="esp-today"><div><b class="num">${e.today.siren}</b><span>ไซเรนดังวันนี้</span></div><div><b class="num">${e.today.light}</b><span>ไฟ LED กล้องเปิดวันนี้</span></div><div><b class="num">${e.offline_after_sec}</b><span>วินาทีที่เงียบแล้วถือว่าหลุด</span></div></div>
  </div>`;
}
function tabEsp32() {
  if (!ESP) return `<div class="loading">กำลังโหลด…</div>`;
  if (!ESPDRAFT) ESPDRAFT = clone(ESP.config);
  const d = ESPDRAFT, dis = owner() ? "" : "disabled", changed = JSON.stringify(d) !== JSON.stringify(ESP.config), det = CONFIG.detection;
  return `<div class="stack">
    <section class="card"><div class="card-h"><h2>สถานะตู้ควบคุม</h2><span class="act small muted">อัปเดตทุก 5 วินาที</span></div>
      <div class="card-b" id="esp-live">${espLive()}</div></section>
    ${owner() ? `<section class="card"><div class="card-h"><h2>สั่งงานด้วยมือ</h2><span class="act small muted">ไซเรนและไฟ LED กล้องต้องใส่ PIN</span></div>
      <div class="card-b stack"><div class="row" style="flex-wrap:wrap">
        <button class="btn" type="button" data-esp="siren">${ic("siren", "sm")}ทดสอบไซเรน ${d.siren_test_sec} วินาที</button>
        <button class="btn" type="button" data-esp="spotlight">${ic("eye", "sm")}เปิดไฟ LED กล้อง</button>
        <button class="btn primary" type="button" data-esp="all_off">${ic("x", "sm")}ดับทั้งหมด</button></div>
        <p class="note">${ic("info", "sm")}ปุ่มเปลี่ยนสถานะที่ระบบถือไว้ ตู้ควบคุมทำตามเมื่อเชื่อมต่อ · ${S.demo ? "โหมดสาธิต: ไม่มีตู้จริง เห็นผลบนหน้าจอเท่านั้น" : "ถ้าตู้หลุด คำสั่งจะมีผลเมื่อกลับมาออนไลน์"}</p></div></section>` : ""}
    <section class="card"><div class="card-h"><h2>การทำงานของตู้</h2></div>
      <div class="card-b stack">
        <div class="set-grid">
          ${numField("e-spotlight_on_sec", "ไฟ LED กล้องดับเองหลังเปิด", d.spotlight_on_sec, 10, 1800, "วินาที", "ใช้ทั้งตอนระบบสั่งและตอนกดเอง", dis)}
          ${numField("e-siren_test_sec", "ทดสอบไซเรนนาน", d.siren_test_sec, 1, 10, "วินาที", "สั้นพอไม่รบกวนบ้านข้างเคียง", dis)}
          ${numField("e-heartbeat_sec", "ตู้ส่งสัญญาณชีพทุก", d.heartbeat_sec, 2, 60, "วินาที", "ต้องสั้นกว่าเวลาที่ถือว่าหลุด", dis)}
        </div>
        <p class="small muted">ไซเรนดับเองเมื่อครบ <b>${det.siren_max_sec}</b> วินาที · หน่วงก่อนเปิดไซเรน <b>${det.siren_delay_sec}</b> วินาที (ยกเลิกได้ด้วย PIN) · แก้ได้ที่ <a href="#/settings/detection">การตรวจจับ</a></p>
      </div></section>
    <section class="card"><div class="card-h"><h2>การเชื่อมต่อ MQTT</h2><span class="act small muted">ส่งให้ตัวเชื่อมตู้ผ่านค่าระบบ</span></div>
      <div class="card-b set-grid">
        <div class="field"><label for="e-mqtt_broker">Broker</label><input id="e-mqtt_broker" class="input" data-k="e-mqtt_broker" value="${esc(d.mqtt_broker)}" spellcheck="false" ${dis}><span class="small muted">เช่น mqtt://192.168.1.2:1883 · ห้ามใส่รหัสผ่าน</span></div>
        <div class="field"><label for="e-mqtt_topic">Topic</label><input id="e-mqtt_topic" class="input" data-k="e-mqtt_topic" value="${esc(d.mqtt_topic)}" spellcheck="false" ${dis}></div>
      </div></section>
    ${saveRow("esp", changed, false)}
    <section class="card"><div class="card-h"><h2>คำสั่งล่าสุด</h2></div>
      ${ESP.recent.length ? `<ul class="sensors" style="padding:4px 20px">${ESP.recent.map((r) => `<li><span class="sd ${r.action === "siren_on" ? "alert" : r.action === "light_on" ? "warn" : "idle"}"></span><span>${ACT_TH[r.action] || r.action} · ${SRC_TH2[r.source] || r.source}${r.incident_id ? ` · <a href="#/incidents/${r.incident_id}">เหตุ #${r.incident_id}</a>` : ""}</span><time class="small muted">${fDay(r.at)} ${fT(r.at)}</time></li>`).join("")}</ul>` : `<div class="empty">${ic("clock")}ยังไม่มีคำสั่ง</div>`}
    </section>
  </div>`;
}
function bindEsp32(root) {
  if (!root.querySelector("#esp-live") || !ESPDRAFT) return;
  bindDraft(root, "e-", ESPDRAFT, () => { DIRTY = JSON.stringify(ESPDRAFT) !== JSON.stringify(ESP.config) ? "ค่าตู้ควบคุมยังไม่ได้บันทึก" : null; refreshSave(root, "esp", !!DIRTY); });
  root.querySelectorAll("[data-esp]").forEach((b) => (b.onclick = () => {
    const target = b.dataset.esp, go = async (pin) => { ESP = await api("/esp32/test", { method: "POST", body: { target, pin } }); const l = document.getElementById("esp-live"); if (l) l.innerHTML = espLive();
      toast({ app: "sys", title: { siren: "สั่งทดสอบไซเรนแล้ว", spotlight: "สั่งเปิดไฟ LED กล้องแล้ว", all_off: "สั่งดับทั้งหมดแล้ว" }[target], body: "" }); };
    if (target === "all_off") go(null).catch(showErr);
    else pinModal(target === "siren" ? "ทดสอบไซเรน" : "เปิดไฟ LED กล้อง", target === "siren" ? `ไซเรนจะดัง ${ESPDRAFT.siren_test_sec} วินาที เสียงดังถึงบ้านข้างเคียง` : `ไฟ LED กล้องจะเปิด ${ESPDRAFT.spotlight_on_sec} วินาทีแล้วดับเอง`, go);
  }));
  onSave(root, "esp", () => { ESPDRAFT = null; DIRTY = null; render(); }, async () => { ESP = await api("/settings/esp32", { method: "PUT", body: ESPDRAFT }); ESPDRAFT = null; DIRTY = null; render(); toast({ app: "sys", title: "บันทึกค่าตู้ควบคุมแล้ว", body: "" }); });
}
/* ปุ่มบันทึก/ยกเลิก ใช้ร่วมกัน · อัปเดตเฉพาะแถบบันทึก ไม่วาดหน้าใหม่ระหว่างพิมพ์ */
function refreshSave(root, key, changed) {
  const row = root.querySelector(`[data-save="${key}"]`)?.closest(".set-save"); if (!row) return;
  row.querySelector("[role=status]").innerHTML = changed ? "<b>ยังไม่ได้บันทึก</b>" : "บันทึกแล้ว"; row.querySelector("[role=status]").className = `small ${changed ? "" : "muted"}`;
  row.querySelector(`[data-save="${key}"]`).disabled = !changed; row.querySelector(`[data-reset="${key}"]`).disabled = !changed;
}
function onSave(root, key, reset, save) {
  const r = root.querySelector(`[data-reset="${key}"]`); if (r) r.onclick = reset;
  const s = root.querySelector(`[data-save="${key}"]`); if (s) s.onclick = () => save().catch(showErr);
}
setInterval(async () => { // สถานะตู้สด: วาดเฉพาะกล่องสถานะ ไม่ทับช่องที่กำลังพิมพ์
  if (!location.hash.startsWith("#/settings/esp32") || !ME || document.hidden) return;
  try { ESP = await api("/esp32"); const l = document.getElementById("esp-live"); if (l) l.innerHTML = espLive(); } catch { /* รอบหน้า */ }
}, 5000);

/* ---------- การแจ้งเตือน: ทดสอบส่ง, ไม่แจ้งซ้ำ, เสียงบนเครื่องนี้ ---------- */
const SOUNDS = { beep2: "บี๊บสองครั้ง", chime: "เสียงระฆัง", siren: "ไซเรนสั้น" };
const soundPref = () => store.get("sound", { on: true, kind: "beep2", intruderOnly: false });
function playAlertSound(level, force) {
  const p = soundPref(); if (!force && (!p.on || (p.intruderOnly && level !== "INTRUDER"))) return;
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)(), t0 = ctx.currentTime;
    const tone = (f, at, dur, type = "sine") => { const o = ctx.createOscillator(), g = ctx.createGain(); o.type = type; o.frequency.setValueAtTime(f, t0 + at);
      g.gain.setValueAtTime(0.0001, t0 + at); g.gain.exponentialRampToValueAtTime(0.25, t0 + at + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t0 + at + dur);
      o.connect(g).connect(ctx.destination); o.start(t0 + at); o.stop(t0 + at + dur + 0.05); return o; };
    if (p.kind === "chime") { tone(880, 0, 0.5); tone(660, 0.25, 0.7); }
    else if (p.kind === "siren") { const o = tone(700, 0, 1.2, "sawtooth"); o.frequency.linearRampToValueAtTime(1200, t0 + 0.6); o.frequency.linearRampToValueAtTime(700, t0 + 1.2); }
    else { tone(1000, 0, 0.15, "square"); tone(1000, 0.25, 0.15, "square"); }
    setTimeout(() => ctx.close(), 2000);
  } catch { /* เบราว์เซอร์ไม่อนุญาตเสียงจนกว่าผู้ใช้จะกดหน้าเว็บ */ }
}
function notifyMoreCards() {
  const p = NPREFS, sp = soundPref(), dis = owner() ? "" : "disabled";
  if (!p) return `<div class="loading">กำลังโหลด…</div>`;
  if (!NDRAFT) NDRAFT = clone(p);
  const changed = JSON.stringify(NDRAFT) !== JSON.stringify(p);
  return `<section class="card"><div class="card-h"><h2>ลดการแจ้งซ้ำ</h2></div>
      <div class="card-b stack">
        <div class="set-grid">${numField("n-cooldown_sec", "เรื่องน่าสงสัยจากจุดเดิม ไม่ส่งซ้ำภายใน", NDRAFT.cooldown_sec, 0, 3600, "วินาที", "0 = ส่งทุกครั้ง · ผู้บุกรุกและระบบขัดข้องส่งเสมอ ไม่ถูกตัด", dis)}</div>
        ${swRow("n-quiet_test", "ฉากทดสอบไม่ส่งออกนอกระบบ", "เปิดตอนซ้อมนำเสนอ จะได้ไม่เปลืองโควตา LINE (ยังบันทึกในประวัติว่าข้ามการส่ง)", NDRAFT.quiet_test, dis)}
        ${saveRow("notify", changed, false)}
      </div></section>
    <section class="card"><div class="card-h"><h2>เสียงเตือนบนเครื่องนี้</h2><span class="act small muted">ตั้งแยกแต่ละเครื่อง</span></div>
      <div class="card-b stack">
        ${swRow("snd-on", "เปิดเสียงเมื่อมีแจ้งเตือนใหม่", "เบราว์เซอร์ต้องเปิดหน้านี้ค้างไว้ และต้องเคยกดหน้าเว็บอย่างน้อยหนึ่งครั้ง", sp.on, "")}
        ${swRow("snd-intruder", "ดังเฉพาะผู้บุกรุก", "ไม่ดังกับเรื่องน่าสงสัยหรือระบบขัดข้อง", sp.intruderOnly, "")}
        <div class="row" style="flex-wrap:wrap"><select class="input" id="snd-kind" aria-label="เสียง" style="max-width:220px">${Object.entries(SOUNDS).map(([k, v]) => `<option value="${k}" ${sp.kind === k ? "selected" : ""}>${v}</option>`).join("")}</select>
          <button class="btn" type="button" data-snd-test>${ic("bell", "sm")}ลองฟัง</button></div>
      </div></section>`;
}
let NDRAFT = null;
function bindNotifyMore(root) {
  root.querySelectorAll("[data-ntest]").forEach((b) => (b.onclick = async () => {
    b.disabled = true; const ch = b.dataset.ntest;
    try { const r = await api("/settings/notify/test", { method: "POST", body: { channel: ch } }); NOTIFY = await api("/settings/notify");
      toast({ app: ch === "line" ? "line" : "tg", title: r.status === "sent" ? `ส่งข้อความทดสอบถึง ${r.recipients} คนแล้ว` : r.status === "dry_run" ? "จำลองการส่งแล้ว" : "ส่งไม่สำเร็จ", body: r.error || "" }); render();
    } catch (e) { showErr(e); b.disabled = false; }
  }));
  if (!root.querySelector("#snd-on")) return;
  const setSp = (k, v) => store.set("sound", { ...soundPref(), [k]: v });
  root.querySelector("#snd-on").onchange = (e) => setSp("on", e.target.checked);
  root.querySelector("#snd-intruder").onchange = (e) => setSp("intruderOnly", e.target.checked);
  root.querySelector("#snd-kind").onchange = (e) => { setSp("kind", e.target.value); playAlertSound("INTRUDER", true); };
  root.querySelector("[data-snd-test]").onclick = () => playAlertSound("INTRUDER", true);
  if (NDRAFT) {
    bindDraft(root, "n-", NDRAFT, () => { DIRTY = JSON.stringify(NDRAFT) !== JSON.stringify(NPREFS) ? "ค่าการแจ้งเตือนยังไม่ได้บันทึก" : null; refreshSave(root, "notify", !!DIRTY); });
    onSave(root, "notify", () => { NDRAFT = null; DIRTY = null; render(); }, async () => { NPREFS = await api("/settings/notify_prefs", { method: "PUT", body: NDRAFT }); NDRAFT = null; DIRTY = null; render(); toast({ app: "sys", title: "บันทึกค่าการแจ้งเตือนแล้ว", body: "" }); });
  }
}

/* ---------- ข้อมูลและการเก็บ ---------- */
function tabData() {
  if (!owner()) return `<div class="empty">${ic("lock")}เฉพาะเจ้าของบ้าน</div>`;
  if (!DATA) return `<div class="loading">กำลังโหลด…</div>`;
  if (!RDRAFT) RDRAFT = clone(DATA.retention);
  const d = DATA, r = RDRAFT, changed = JSON.stringify(r) !== JSON.stringify(d.retention);
  const reducing = ["incidents_days", "notify_log_days", "audit_days"].some((k) => r[k] < d.retention[k]);
  const lp = d.last_purge;
  return `<div class="stack">
    <section class="card"><div class="card-h"><h2>ข้อมูลในระบบตอนนี้</h2><span class="act small muted">ขนาดฐานข้อมูล ${fBytes(d.db_bytes)}</span></div>
      <div class="card-b"><div class="esp-today data-counts">
        <div><b class="num">${d.counts.incidents}</b><span>เหตุการณ์ (ฉากทดสอบ ${d.counts.test_incidents})</span></div>
        <div><b class="num">${d.counts.events}</b><span>เหตุย่อย</span></div>
        <div><b class="num">${d.counts.notifications}</b><span>ประวัติการแจ้งเตือน</span></div>
        <div><b class="num">${d.counts.audit}</b><span>บันทึกการแก้ไข</span></div></div>
        <p class="small muted" style="margin-top:12px">เหตุการณ์เก่าสุด ${d.oldest_incident ? `${fDay(d.oldest_incident)} ${fHM(d.oldest_incident)}` : "–"} · ล้างล่าสุด ${lp ? `${fDay(lp.at)} ${fHM(lp.at)} (ลบเหตุการณ์ ${lp.incidents} เรื่อง)` : "ยังไม่เคย"}</p></div></section>
    <section class="card"><div class="card-h"><h2>ระยะเก็บข้อมูล</h2></div>
      <div class="card-b stack">
        <div class="set-grid">
          ${numField("r-incidents_days", "เก็บเหตุการณ์และหลักฐาน", r.incidents_days, 7, 3650, "วัน", `เกินกำหนดตอนนี้ ${d.expired.incidents} เรื่อง`, "")}
          ${numField("r-notify_log_days", "เก็บประวัติแจ้งเตือนและรีสตาร์ท", r.notify_log_days, 7, 3650, "วัน", `เกินกำหนดตอนนี้ ${d.expired.notifications} รายการ`, "")}
          ${numField("r-audit_days", "เก็บบันทึกการแก้ไข", r.audit_days, 30, 3650, "วัน", `เกินกำหนดตอนนี้ ${d.expired.audit} รายการ`, "")}
        </div>
        ${swRow("r-auto_purge", "ล้างข้อมูลที่เกินกำหนดเองทุกวัน 03:00", "ปิดไว้ถ้าต้องการเก็บไว้ตรวจก่อนลบเอง", r.auto_purge, "")}
        ${saveRow("retention", changed, reducing)}
      </div></section>
    <section class="card"><div class="card-h"><h2>ล้างข้อมูล</h2><span class="act small muted">ต้องใส่ PIN · ย้อนกลับไม่ได้</span></div>
      <div class="card-b stack">
        <div class="purge-row"><div><b>ลบข้อมูลที่เกินระยะเก็บตอนนี้</b><p class="small muted">ตามค่าที่บันทึกไว้ด้านบน · เหตุการณ์ ${d.expired.incidents} เรื่อง, แจ้งเตือน ${d.expired.notifications}, บันทึกการแก้ไข ${d.expired.audit}</p></div>
          <button class="btn" type="button" data-purge="expired" ${d.expired.incidents + d.expired.notifications + d.expired.audit ? "" : "disabled"}>${ic("trash", "sm")}ลบที่เกินกำหนด</button></div>
        <div class="purge-row"><div><b>ลบเฉพาะฉากทดสอบ</b><p class="small muted">ล้างเหตุจากแผงนำเสนอ ${d.counts.test_incidents} เรื่อง ไม่แตะเหตุจริง</p></div>
          <button class="btn ghost-danger" type="button" data-purge="test" ${d.counts.test_incidents ? "" : "disabled"}>${ic("trash", "sm")}ลบฉากทดสอบ</button></div>
        <div class="purge-row"><div><b>ส่งออกก่อนลบ</b><p class="small muted">ไฟล์ CSV เหตุการณ์ย้อนหลัง 30 วัน เปิดด้วย Excel ได้</p></div>
          <a class="btn" href="${API}/reports/export.csv?days=30&include_test=true">${ic("download", "sm")}ส่งออก CSV</a></div>
      </div></section>
  </div>`;
}
function bindData(root) {
  if (!RDRAFT || !root.querySelector("[data-purge]")) return;
  bindDraft(root, "r-", RDRAFT, () => {
    DIRTY = JSON.stringify(RDRAFT) !== JSON.stringify(DATA.retention) ? "ระยะเก็บข้อมูลยังไม่ได้บันทึก" : null; refreshSave(root, "retention", !!DIRTY);
    const reducing = ["incidents_days", "notify_log_days", "audit_days"].some((k) => RDRAFT[k] < DATA.retention[k]);
    const b = root.querySelector('[data-save="retention"]'); if (b) b.innerHTML = `${reducing ? ic("lock", "sm") : ""}บันทึก${reducing ? " (ใส่ PIN)" : ""}`;
  });
  onSave(root, "retention", () => { RDRAFT = null; DIRTY = null; render(); }, async () => {
    const reducing = ["incidents_days", "notify_log_days", "audit_days"].some((k) => RDRAFT[k] < DATA.retention[k]);
    const go = async (pin) => { DATA = await api("/settings/retention", { method: "PUT", body: { ...RDRAFT, pin } }); RDRAFT = null; DIRTY = null; render(); toast({ app: "sys", title: "บันทึกระยะเก็บข้อมูลแล้ว", body: "" }); };
    if (reducing) pinModal("ลดระยะเก็บข้อมูล", "หลักฐานเก่าจะถูกลบเร็วขึ้น ต้องใส่ PIN", go); else await go(null);
  });
  root.querySelectorAll("[data-purge]").forEach((b) => (b.onclick = () => { const scope = b.dataset.purge;
    pinModal(scope === "test" ? "ลบฉากทดสอบ" : "ลบข้อมูลที่เกินกำหนด", scope === "test" ? `ลบเหตุจากฉากทดสอบ ${DATA.counts.test_incidents} เรื่อง ย้อนกลับไม่ได้` : "ลบตามระยะเก็บที่ตั้งไว้ ย้อนกลับไม่ได้", async (pin) => {
      const r = await api("/data/purge", { method: "POST", body: { scope, pin } }); DATA = r.stats; render();
      toast({ app: "sys", title: "ลบข้อมูลแล้ว", body: `เหตุการณ์ ${r.incidents} · แจ้งเตือน ${r.notifications} · บันทึก ${r.audit}` }); }); }));
}

/* ---------- ระบบ: ออกจากระบบอัตโนมัติ ---------- */
function sysPrefsCard() {
  if (!SYSCFG) return "";
  if (!SYSDRAFT) SYSDRAFT = clone(SYSCFG);
  const changed = JSON.stringify(SYSDRAFT) !== JSON.stringify(SYSCFG);
  return `<section class="card"><div class="card-h"><h2>การใช้งาน</h2></div>
    <div class="card-b stack"><div class="set-grid">${numField("y-idle_logout_min", "ออกจากระบบเองเมื่อไม่ได้ใช้งาน", SYSDRAFT.idle_logout_min, 0, 240, "นาที", "0 = ไม่ออกเอง · เตือนก่อน 1 นาที · หน้าแดชบอร์ดที่เปิดค้างเป็นจอแสดงผลก็ออกเหมือนกัน", "")}</div>
    ${saveRow("system", changed, false)}</div></section>`;
}
function bindSysPrefs(root) {
  if (!SYSDRAFT || !root.querySelector('[data-save="system"]')) return;
  bindDraft(root, "y-", SYSDRAFT, () => { DIRTY = JSON.stringify(SYSDRAFT) !== JSON.stringify(SYSCFG) ? "ค่าระบบยังไม่ได้บันทึก" : null; refreshSave(root, "system", !!DIRTY); });
  onSave(root, "system", () => { SYSDRAFT = null; DIRTY = null; render(); }, async () => { SYSCFG = await api("/settings/system", { method: "PUT", body: SYSDRAFT }); SYSDRAFT = null; DIRTY = null; render(); toast({ app: "sys", title: "บันทึกค่าระบบแล้ว", body: "" }); });
}
let LAST_ACT = Date.now(), IDLE_WARNED = false;
["pointerdown", "keydown", "wheel", "touchstart"].forEach((ev) => addEventListener(ev, () => { LAST_ACT = Date.now(); IDLE_WARNED = false; }, { passive: true }));
setInterval(async () => {
  if (!ME || !SYSCFG || !SYSCFG.idle_logout_min) return;
  const idle = (Date.now() - LAST_ACT) / 60000, lim = SYSCFG.idle_logout_min;
  if (idle >= lim - 1 && !IDLE_WARNED) { IDLE_WARNED = true; toast({ app: "sys", title: "จะออกจากระบบใน 1 นาที", body: "แตะหน้าจอเพื่อใช้งานต่อ" }); }
  if (idle >= lim) { await api("/auth/logout", { method: "POST" }).catch(() => {}); ME = null; WS?.close(); location.hash = "#/login"; render(); toast({ app: "sys", title: "ออกจากระบบแล้ว", body: `ไม่ได้ใช้งาน ${lim} นาที` }); }
}, 15000);

function bindSettingsMore(root) {
  bindEsp32(root); bindData(root); bindNotifyMore(root); bindSysPrefs(root);
  const nav = root.querySelector(".set-nav"), cur = nav?.querySelector("a[aria-current]"); // มือถือ: เลื่อนเมนูให้เห็นหมวดที่เลือก
  if (cur && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = cur.offsetLeft - (nav.clientWidth - cur.offsetWidth) / 2;
}
