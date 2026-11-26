import { defineConfig } from "vite";

// public/ holds the fonts and the timber ground; card faces come from the card image folder through the
// shell (cards:// scheme) or the bridge (/cards/...), never from the bundle.
const bridge = process.env.GRANDLINE_BRIDGE ?? "http://127.0.0.1:1430";

export default defineConfig({
  clearScreen: false,
  server: {
    port: 1420,
    strictPort: true,
    proxy: {
      "/engine": { target: bridge.replace(/^http/, "ws"), ws: true },
      "/cards": bridge,
      "/settings": bridge,
      "/decks": bridge,
    },
  },
  build: { target: "safari17", outDir: "dist", emptyOutDir: true, sourcemap: false },
});
