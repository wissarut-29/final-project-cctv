# AI-IDS Dashboard Style Polish Implementation Plan

**Goal:** Refine the existing camera-first dashboard and add original, CCTV-specific project imagery without changing system behavior.

**Architecture:** Keep the plain JavaScript app and layer visual changes in `web/style-minimal.css`; touch page markup only where empty-state images need a stable consumer. Store project-ready images in `web/assets/` and document their source and prompts in `web/assets/CREDITS.md`.

**Tech Stack:** HTML, CSS, plain JavaScript, generated JPG/WebP assets.

**Spec:** `handoffงาน/รวม/สั่งงาน_Codex_แต่งหน้าแดชบอร์ดและสร้างภาพ_02ธ.ค.69.md`; UI constraints also follow `handoffงาน/รวม/Dashboard_Spec_SmartHome.md` and repository `AGENTS.md`.

## Global Constraints

- Keep AI-IDS green as the primary color; keep NORMAL grey, SUSPICIOUS amber, INTRUDER red, FAIL_SAFE purple.
- Keep two modes only: อยู่บ้าน / ไม่อยู่บ้าน; keep LINE as the only notification channel.
- Keep one front camera; do not add sensor or external floodlight UI/art.
- Do not change backend logic or remove existing features.
- Keep external scripts and fonts out; respect the existing CSP and Thai IBM Plex Sans font.
- New raster assets belong in `web/assets/`; each web asset must be at most 300 KB.

## Review Focus

- Dark theme text and controls remain readable at 4.5:1 contrast or better.
- At 375 px wide, pages have no horizontal overflow and touch targets remain at least 44 px.
- Camera overlays remain legible on bright and dark footage.
- Generated imagery contains no text, logos, sensors, extra cameras, or floodlights unless a slide-system element explicitly calls for its existing named hardware.

---

### Task 1: Refine Existing Dashboard Pages

**Files:**
- Modify: `web/style-minimal.css`
- Modify only if needed: `web/app.js`, `web/config-ui.js`, `web/settings-more.js`
- Modify: `web/index.html` asset version query

- [ ] Review current dashboard, incident, detail, summary, reports, health, login, and settings states.
- [ ] Refine camera overlays, current-status hierarchy, siren countdown/cancel affordance, equipment tiles, and incident timeline.
- [ ] Check light and dark themes at desktop and 375 px; keep controls and functions intact.
- [ ] Capture before/after views in `.screenshots/` when a browser attached to the project server is available.

### Task 2: Add Project Imagery

**Files:**
- Create: `web/assets/` login and three empty-state images
- Create: two 1920×1080 slide/book images when generation is available
- Modify: `web/assets/CREDITS.md`
- Modify: image consumers only where the app currently renders the related state

- [ ] Generate original Thai-home CCTV login art and distinct safe, offline-camera, and obstructed-camera illustrations.
- [ ] Generate two system-overview illustrations with the approved camera, controller, siren, phone, and server components.
- [ ] Keep each web image below 300 KB and record tool, prompt, and date.

### Task 3: Verify

- [ ] Run the repository's existing 48-test suite.
- [ ] Check changed asset paths and version query strings.
- [ ] Review `git diff` to confirm no backend logic or unrelated files changed.
