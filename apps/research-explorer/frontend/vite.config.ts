import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";
import { REPO_ROOT, SOURCE_DIRS, computeApiBuild } from "./scripts/api-build.mjs";

/** `virtual:api-build`: the backend source hash this frontend expects the API to report. */
function apiBuild(): Plugin {
  const id = "virtual:api-build";
  const resolved = "\0" + id;
  const watched = SOURCE_DIRS.map(([dir]) => path.join(REPO_ROOT, dir));
  return {
    name: "api-build",
    resolveId: (source) => (source === id ? resolved : undefined),
    load: (source) =>
      source === resolved ? `export const apiBuild = ${JSON.stringify(computeApiBuild())};` : undefined,
    configureServer(server) {
      server.watcher.add(watched);
      const refresh = (file: string) => {
        if (!file.endsWith(".py") || !watched.some((dir) => file.startsWith(dir + path.sep))) return;
        const module = server.moduleGraph.getModuleById(resolved);
        if (module) server.moduleGraph.invalidateModule(module);
        server.ws.send({ type: "full-reload" });
      };
      server.watcher.on("change", refresh).on("add", refresh).on("unlink", refresh);
    },
  };
}

export default defineConfig({
  plugins: [react(), apiBuild()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: process.env.EXPLORER_DEV_API_ORIGIN || "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  preview: {
    host: "127.0.0.1",
    port: 4173,
    strictPort: true,
    proxy: {
      "/api": {
        target: process.env.EXPLORER_DEV_API_ORIGIN || "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
