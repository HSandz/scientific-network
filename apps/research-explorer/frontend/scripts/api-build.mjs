// Hash of the backend sources in this checkout. Must match backend/build_info.py.
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../../..");

export const SOURCE_DIRS = [
  ["apps/research-explorer/backend", false],
  ["apps/research-explorer/backend/api", false],
  ["apps/research-explorer/backend/models", false],
  ["apps/research-explorer/backend/repositories", false],
  ["apps/research-explorer/backend/services", false],
  ["src/scientific_network/rag", true],
];

function pythonFiles(dir, recurse) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return recurse ? pythonFiles(full, true) : [];
    return entry.name.endsWith(".py") ? [full] : [];
  });
}

export function computeApiBuild(root = REPO_ROOT) {
  const files = [];
  for (const [directory, recurse] of SOURCE_DIRS) {
    const base = path.join(root, directory);
    if (!existsSync(base)) return "";
    for (const full of pythonFiles(base, recurse)) {
      files.push([path.relative(root, full).split(path.sep).join("/"), full]);
    }
  }
  files.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  const digest = createHash("sha256");
  for (const [relative, full] of files) {
    digest.update(relative + "\0");
    digest.update(readFileSync(full));
    digest.update("\0");
  }
  return digest.digest("hex").slice(0, 12);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.stdout.write(computeApiBuild());
}
