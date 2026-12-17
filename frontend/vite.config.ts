import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// The UI is served on its own port and forwards /api requests to the backend, so the browser only ever
// talks to the frontend's URL. Settings come from frontend/.env (see .env.example):
//   BACKEND_URL   where the backend runs            (default http://127.0.0.1:8000)
//   VITE_API_URL  call a backend URL directly instead of forwarding (leave empty to forward)
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const proxy = { "/api": { target: env.BACKEND_URL || "http://127.0.0.1:8000", changeOrigin: true } };
  return {
    plugins: [react()],
    server: { port: 5173, proxy },     // npm run dev
    preview: { port: 4173, proxy },    // npm run preview (serves the built dist/)
  };
});
