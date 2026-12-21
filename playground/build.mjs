import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");

const pkgSrc = join(root, "wasm2sql");
const pkgDst = join(here, "py", "wasm2sql");
rmSync(join(here, "py"), { recursive: true, force: true });
mkdirSync(pkgDst, { recursive: true });
const files = readdirSync(pkgSrc).filter((f) => f.endsWith(".py") || f.endsWith(".wasm")).sort();
for (const f of files) copyFileSync(join(pkgSrc, f), join(pkgDst, f));
writeFileSync(join(here, "py", "manifest.json"), JSON.stringify({ files }, null, 1) + "\n");

const exDst = join(here, "examples");
mkdirSync(exDst, { recursive: true });
for (const f of readdirSync(join(root, "examples", "wasm")).filter((f) => f.endsWith(".wasm"))) {
  copyFileSync(join(root, "examples", "wasm", f), join(exDst, f));
}

const sqliteDist = join(here, "node_modules", "@sqlite.org", "sqlite-wasm", "dist");
if (existsSync(sqliteDist)) {
  const vendor = join(here, "vendor", "sqlite");
  mkdirSync(vendor, { recursive: true });
  const bundle = readdirSync(sqliteDist).find((f) => f.startsWith("sqlite3-bundler-friendly") && f.endsWith(".mjs"));
  copyFileSync(join(sqliteDist, bundle), join(vendor, "sqlite3.mjs"));
  copyFileSync(join(sqliteDist, "sqlite3.wasm"), join(vendor, "sqlite3.wasm"));
  copyFileSync(join(sqliteDist, "LICENSE.md"), join(vendor, "LICENSE.md"));
  copyFileSync(join(sqliteDist, "sqlite3-opfs-async-proxy.js"), join(vendor, "sqlite3-opfs-async-proxy.js"));
  const src = readFileSync(join(sqliteDist, bundle), "utf8");
  const name = src.match(/export \{ (\w+) as (\w+) \};\s*$/)[2];
  writeFileSync(join(vendor, "index.mjs"), `export { ${name} as default } from "./sqlite3.mjs";\n`);
}

console.log("copied %d package files, examples and sqlite-wasm", files.length);
