import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";

// The trial assets live one level up and are read in place (never copied by hand);
// Vite copies them into dist at build time, and Tauri embeds dist in the binary.
export default defineConfig({
  publicDir: fileURLToPath(new URL("../assets", import.meta.url)),
  clearScreen: false,
  server: { port: 1420, strictPort: true },
  build: { target: "safari17", outDir: "dist", emptyOutDir: true, sourcemap: false },
});
