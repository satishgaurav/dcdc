import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";
import { defineConfig, lazyPlugins } from "vite-plus";

const pkg = JSON.parse(readFileSync("package.json", "utf8")) as { version: string };

// https://vite.dev/config/
export default defineConfig({
  // the path the app is served under; DCDC_BASE=/tool/dcdc/ behind a sub-path
  base: process.env.DCDC_BASE || "/",
  fmt: {},
  lint: {
    plugins: ["react", "typescript", "oxc"],
    rules: {
      "react/rules-of-hooks": "error",
      "react/only-export-components": ["warn", { allowConstantExport: true }],
      "vite-plus/prefer-vite-plus-imports": "error",
    },
    options: { typeAware: true, typeCheck: true },
    jsPlugins: [{ name: "vite-plus", specifier: "vite-plus/oxlint-plugin" }],
  },
  plugins: lazyPlugins(() => [react(), tailwindcss()]),
  define: { __APP_VERSION__: JSON.stringify(pkg.version) },
  // the Python API (uv run dcdc-web) answers /api while the dev server serves the UI
  server: { proxy: { "/api": "http://127.0.0.1:8766" } },
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
