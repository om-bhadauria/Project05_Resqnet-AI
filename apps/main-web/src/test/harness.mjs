/**
 * Bundles src/test/entry.ts with esbuild (already a Vite dependency) into a
 * temporary ES module and imports it. This keeps the Node test runner free of
 * a new test framework while still executing the real TypeScript + React
 * components.
 *
 * The bundle is written under the app's node_modules cache so Node resolves
 * React from the application's own dependency tree. One bundle is built per
 * test process and removed on exit.
 */

import { build } from "esbuild";
import { mkdir, rm } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ENTRY = fileURLToPath(new URL("./entry.ts", import.meta.url));
const APP_ROOT = fileURLToPath(new URL("../../", import.meta.url));
const CACHE_DIR = join(APP_ROOT, "node_modules", ".cache", "resqnet-main-web-tests");

let pending = null;

async function bundleAndImport() {
  await mkdir(CACHE_DIR, { recursive: true });
  const outfile = join(CACHE_DIR, `entry-${process.pid}.mjs`);

  await build({
    entryPoints: [ENTRY],
    outfile,
    bundle: true,
    platform: "node",
    format: "esm",
    target: "node20",
    jsx: "automatic",
    loader: { ".css": "empty" },
    define: { "import.meta.env": "{}" },
    // React stays external so the test bundle and the renderer share the
    // application's single React instance (and Node's CJS interop).
    external: ["react", "react/jsx-runtime", "react-dom", "react-dom/server"],
    logLevel: "silent",
  });

  const module = await import(pathToFileURL(outfile).href);

  process.once("exit", async () => {
    try {
      await rm(outfile, { force: true });
    } catch {
      // A leftover cache file is ignored by Git and safe to overwrite.
    }
  });

  return module;
}

export function loadTestModule() {
  if (!pending) {
    pending = bundleAndImport();
  }
  return pending;
}
