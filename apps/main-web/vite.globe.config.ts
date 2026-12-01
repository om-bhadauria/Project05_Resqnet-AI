import { fileURLToPath } from "node:url";
import path from "path";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

/**
 * Standalone build of the renderer-only globe module. Output is a static
 * bundle with relative asset URLs so a host can serve it from an application
 * asset origin. It contains no API endpoint, no token, and no website shell.
 */
export default defineConfig({
  root: fileURLToPath(new URL("./globe-webview", import.meta.url)),
  base: "./",
  plugins: [react()],
  resolve: {
    alias: {
      "@resqnet/web-geospatial": path.resolve(__dirname, "../../packages/web-geospatial/src"),
      react: path.resolve(__dirname, "node_modules/react"),
      "react-dom": path.resolve(__dirname, "node_modules/react-dom"),
    },
    dedupe: ["react", "react-dom"],
  },
  build: {
    outDir: fileURLToPath(new URL("./dist-globe", import.meta.url)),
    emptyOutDir: true,
    target: "es2020",
    assetsInlineLimit: 0,
  },
});
