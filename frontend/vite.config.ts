import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// สร้างไฟล์ไว้ที่ dist/ แล้วให้ FastAPI เสิร์ฟจาก origin เดียวกับ API (/api/v1, /ws) · ไม่โหลดอะไรจาก CDN (ผ่าน CSP เดิม)
export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss()],
  build: { outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 900 },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/samples": "http://127.0.0.1:8000",
      "/ws": { target: "ws://127.0.0.1:8000", ws: true, headers: { origin: "http://127.0.0.1:8000" } },
    },
  },
});
