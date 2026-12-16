import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api": process.env.PLANTSELECT_API_URL || "http://127.0.0.1:8000",
      "/health": process.env.PLANTSELECT_API_URL || "http://127.0.0.1:8000",
    },
  },
  preview: { host: "127.0.0.1" },
});
