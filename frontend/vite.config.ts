import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/health": "http://localhost:8000",
      "/auth": "http://localhost:8000",
      "/profile": "http://localhost:8000",
      "/users": "http://localhost:8000",
      "/restaurants": "http://localhost:8000",
      "/cart": "http://localhost:8000",
      "/carts": "http://localhost:8000",
      "/orders": "http://localhost:8000",
      "/agent": "http://localhost:8000",
    },
  },
});
