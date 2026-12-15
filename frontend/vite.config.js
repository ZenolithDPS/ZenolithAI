import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(() => {
  const raw = process.env.ZENOLITH_API_TOKEN || "";
  const token = !raw || raw === "test-token" ? "dev-token" : raw;
  return {
    plugins: [react()],
    server: {
      host: "127.0.0.1",
      port: 5173,
      proxy: {
        "/api": {
          target: "http://127.0.0.1:8787",
          headers: { Authorization: `Bearer ${token}` },
        },
      },
    },
  };
});
