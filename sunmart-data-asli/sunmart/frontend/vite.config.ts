import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Semua request /api diteruskan ke FastAPI (di Docker: http://api:8000).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": process.env.VITE_API_PROXY ?? "http://localhost:8000" },
  },
});
