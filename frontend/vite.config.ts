import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        rewrite: (path) => {
          // UC2's FastAPI route already starts with /api/v1.
          if (path.startsWith("/api/v1/")) {
            return path;
          }

          // UC1's legacy backend route is /wireframe/generate.
          return path.replace(/^\/api/, "");
        },
      },
    },
  },
});