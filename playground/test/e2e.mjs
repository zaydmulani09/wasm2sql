import { spawn } from "node:child_process";
import { mkdirSync, readFileSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { EXAMPLES } from "../examples.js";

const here = join(dirname(fileURLToPath(import.meta.url)), "..");
const shots = join(here, "screenshots");
const CDN = "https://cdn.jsdelivr.net/npm/pyodide@314.0.8/";
const port = 8000 + Math.floor(Math.random() * 1000);
const offline = process.argv.includes("--offline-pyodide");
mkdirSync(shots, { recursive: true });


async function waitForServer() {
  for (let i = 0; i < 100; i++) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/index.html`);
      if (res.ok) return;
    } catch {}
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("server did not start");
}

async function routePyodide(context) {
  await context.route(CDN + "**", (route) => {
    const file = join(here, "node_modules", "pyodide", route.request().url().slice(CDN.length).split("?")[0]);
    if (!existsSync(file)) return route.fulfill({ status: 404 });
    const type = file.endsWith(".wasm") ? "application/wasm" : file.endsWith(".mjs") ? "text/javascript" : file.endsWith(".json") ? "application/json" : "application/octet-stream";
    return route.fulfill({ status: 200, body: readFileSync(file), headers: { "content-type": type, "access-control-allow-origin": "*" } });
  });
}

async function check(page, ex) {
  await page.click(`.example[data-id="${ex.id}"]`);
  await page.waitForFunction((id) => {
    const b = document.querySelector(`.example[data-id="${id}"]`);
    return b.getAttribute("aria-checked") === "true" && !document.getElementById("compile").disabled;
  }, ex.id);
  await page.waitForFunction((name) => document.getElementById("export").value === name, ex.export);
  await page.click("#compile");
  await page.waitForFunction(() => document.getElementById("s-size").textContent !== "-", null, { timeout: 120000 });
  await page.click("#run");
  await page.waitForFunction(() => document.getElementById("verdict").dataset.state !== "idle", null, { timeout: 300000 });
  const state = await page.getAttribute("#verdict", "data-state");
  const text = await page.textContent("#verdict");
  return { state, text, sql: await page.textContent("#r-sql-value"), native: await page.textContent("#r-native-value") };
}

let failures = 0;
const browser = await chromium.launch();
const server = spawn("python3", ["-m", "http.server", String(port), "--bind", "127.0.0.1"], { cwd: here, stdio: "ignore" });
try {
  await waitForServer();
  for (const [theme, viewport] of [["dark", { width: 1440, height: 1000 }], ["light", { width: 1440, height: 1000 }]]) {
    const context = await browser.newContext({ viewport, colorScheme: theme, deviceScaleFactor: 1 });
    if (offline) await routePyodide(context);
    const page = await context.newPage();
    page.on("pageerror", (e) => console.log("page error:", e.message));
    await page.goto(`http://127.0.0.1:${port}/`);
    await page.waitForFunction(() => [...document.querySelectorAll(".engine")].every((e) => e.dataset.state === "ready"), null, { timeout: 180000 });
    const list = theme === "dark" ? EXAMPLES : EXAMPLES.slice(0, 1);
    for (const ex of list) {
      const r = await check(page, ex);
      const ok = r.state === "match" && r.sql === r.native;
      if (!ok) failures++;
      console.log(`${ok ? "ok  " : "FAIL"} ${theme} ${ex.id}: ${r.text}`);
      await page.screenshot({ path: join(shots, `${theme}-${ex.id}.png`), fullPage: true });
    }
    await context.close();
  }
  const mobile = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, colorScheme: "dark" });
  if (offline) await routePyodide(mobile);
  const page = await mobile.newPage();
  await page.goto(`http://127.0.0.1:${port}/?example=lisp`);
  await page.waitForFunction(() => [...document.querySelectorAll(".engine")].every((e) => e.dataset.state === "ready"), null, { timeout: 180000 });
  const r = await check(page, EXAMPLES.find((e) => e.id === "lisp"));
  if (r.state !== "match") failures++;
  console.log(`${r.state === "match" ? "ok  " : "FAIL"} mobile lisp: ${r.text}`);
  await page.screenshot({ path: join(shots, "mobile-lisp.png"), fullPage: true });
  await mobile.close();
} finally {
  await browser.close();
  server.kill();
}
console.log(failures ? `${failures} failed` : "all passed");
process.exit(failures ? 1 : 0);
