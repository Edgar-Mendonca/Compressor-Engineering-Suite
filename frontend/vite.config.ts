import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import solid from "vite-plugin-solid";

// 0.7.0: the window shell is SolidJS (src/shell/**, files start with /** @jsxImportSource solid-js */); the module
// pages stay React islands until they are ported. Each plugin compiles only its own files.
// The FastAPI backend runs on :8000 during development.
export default defineConfig({
  plugins: [solid({ include: ["src/shell/**"] }), react({ exclude: [/[\\/]src[\\/]shell[\\/]/] })],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  build: { chunkSizeWarningLimit: 6000 },
});
