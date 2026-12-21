import { test, before } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, readFileSync, symlinkSync } from "node:fs";
import { register } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { JSDOM } from "jsdom";
import { EXAMPLES } from "../examples.js";

const here = join(dirname(fileURLToPath(import.meta.url)), "..");
const CDN = "https://cdn.jsdelivr.net/npm/pyodide@314.0.8/";
const pyodideDir = join(here, "node_modules", "pyodide");

const hooks = `
export async function resolve(specifier, context, next) {
  if (specifier.startsWith(${JSON.stringify(CDN)})) {
    return { url: ${JSON.stringify(pathToFileURL(pyodideDir).href)} + "/" + specifier.slice(${CDN.length}), shortCircuit: true };
  }
  return next(specifier, context);
}`;
register("data:text/javascript," + encodeURIComponent(hooks));

const sandbox = mkdtempSync(join(tmpdir(), "w2s-dom-"));
mkdirSync(join(sandbox, "https:", "cdn.jsdelivr.net", "npm"), { recursive: true });
symlinkSync(pyodideDir, join(sandbox, "https:", "cdn.jsdelivr.net", "npm", "pyodide@314.0.8"));
process.chdir(sandbox);

const realFetch = globalThis.fetch;
globalThis.fetch = async (input, init) => {
  const raw = typeof input === "string" ? input : input.url || String(input);
  let path = null;
  if (raw.startsWith("file://")) path = fileURLToPath(raw);
  else if (!/^[a-z]+:/i.test(raw)) path = join(here, raw);
  if (path === null) return realFetch(input, init);
  try {
    const body = readFileSync(path);
    const type = path.endsWith(".wasm") ? "application/wasm" : "application/octet-stream";
    return new Response(body, { status: 200, headers: { "content-type": type } });
  } catch {
    return new Response("not found", { status: 404 });
  }
};

const html = readFileSync(join(here, "index.html"), "utf8").replace(/<script[\s\S]*?<\/script>/g, "");
const dom = new JSDOM(html, { url: "http://localhost/playground/" });
const { window } = dom;
const document = window.document;

let workerCount = 0;
class FakeWorker {
  constructor(url) {
    globalThis.onmessage = null;
    globalThis.postMessage = (data) => setTimeout(() => this.onmessage && this.onmessage({ data }), 0);
    this.loaded = import(`${url.href}?instance=${workerCount++}`);
  }
  postMessage(data) {
    this.loaded.then(() => setTimeout(() => globalThis.onmessage({ data }), 0));
  }
  terminate() {}
}

Object.assign(globalThis, {
  window,
  document,
  localStorage: window.localStorage,
  location: window.location,
  matchMedia: () => ({ matches: false }),
  requestAnimationFrame: (cb) => setTimeout(cb, 0),
  Worker: FakeWorker,
});
document.documentElement.dataset.theme = "light";

const $ = (id) => document.getElementById(id);

async function waitFor(check, what, ms = 120000) {
  const start = Date.now();
  while (!check()) {
    if (Date.now() - start > ms) throw new Error("timed out waiting for " + what);
    await new Promise((r) => setTimeout(r, 25));
  }
}

before(async () => {
  await import("../app.js");
  await waitFor(() => [...document.querySelectorAll(".engine")].every((e) => e.dataset.state === "ready"), "engines");
});

for (const ex of EXAMPLES) {
  test(`page: ${ex.id} compiles, runs and matches native`, async () => {
    document.querySelector(`.example[data-id="${ex.id}"]`).click();
    await waitFor(() => $("export").value === ex.export && !$("compile").disabled && $("module-info").textContent.includes(ex.file), "module " + ex.id);
    $("compile").click();
    await waitFor(() => $("s-size").textContent !== "-", "compile " + ex.id);
    assert.ok($("code").classList.contains("has-sql"));
    assert.match($("code-lines").textContent, /WITH RECURSIVE/);
    $("run").click();
    await waitFor(() => $("verdict").dataset.state !== "idle", "run " + ex.id);
    assert.equal($("verdict").dataset.state, "match", $("verdict").textContent + " " + $("r-sql-value").textContent);
    assert.equal($("r-sql-value").textContent, $("r-native-value").textContent);
    assert.notEqual($("r-sql-steps").textContent, "-");
  });
}

test("page: changing inputs recompiles on run", async () => {
  document.querySelector('.example[data-id="sha256"]').click();
  await waitFor(() => $("export").value === "sha256_hex" && !$("run").disabled, "sha256");
  $("input").value = "abc";
  $("input").dispatchEvent(new window.Event("input"));
  $("run").click();
  await waitFor(() => $("verdict").dataset.state !== "idle", "run");
  assert.equal($("r-sql-value").textContent, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
});

test("page: hex input and argument mode", async () => {
  document.querySelector('.example[data-id="fib"]').click();
  await waitFor(() => $("export").value === "fib" && !$("run").disabled, "fib");
  $("export").value = "fact";
  $("export").dispatchEvent(new window.Event("change"));
  const arg = $("args").querySelector("input");
  arg.value = "21";
  arg.dispatchEvent(new window.Event("input"));
  $("run").click();
  await waitFor(() => $("verdict").dataset.state !== "idle", "fact");
  assert.equal($("verdict").dataset.state, "match");
  assert.equal($("r-sql-value").textContent, "-4249290049419214848");
  document.querySelector('.example[data-id="crc32"]').click();
  await waitFor(() => $("export").value === "crc32" && !$("run").disabled, "crc32");
  document.querySelector('#format button[data-format="hex"]').click();
  $("input").value = "68 65 6c 6c 6f";
  $("input").dispatchEvent(new window.Event("input"));
  assert.equal($("input-info").textContent, "5 bytes");
  $("run").click();
  await waitFor(() => $("verdict").dataset.state !== "idle", "crc32 hex");
  assert.equal($("r-sql-value").textContent, "907060870 (0x3610a686)");
});

test("page: compile errors are shown", async () => {
  document.querySelector('.example[data-id="fib"]').click();
  await waitFor(() => $("export").value === "fib" && !$("run").disabled, "fib");
  const arg = $("args").querySelector("input");
  arg.value = "abc";
  arg.dispatchEvent(new window.Event("input"));
  $("compile").click();
  await waitFor(() => $("call-error").textContent !== "", "error");
  assert.match($("call-error").textContent, /invalid literal/);
});
