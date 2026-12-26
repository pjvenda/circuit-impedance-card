import { defineConfig } from "vite";

export default defineConfig({
  build: {
    target: "es2021",
    // Keep the directory itself: it is bind-mounted into the HA container.
    emptyOutDir: false,
    lib: {
      entry: "src/circuit-impedance-card.ts",
      formats: ["es"],
      fileName: () => "circuit-impedance-card.js",
    },
  },
});
