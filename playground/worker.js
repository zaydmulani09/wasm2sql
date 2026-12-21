import sqlite3InitModule from "./vendor/sqlite/index.mjs";
import { createCompiler, runSql, runNative } from "./core.js";

const PYODIDE = "https://cdn.jsdelivr.net/npm/pyodide@314.0.8/";
const base = new URL("./", import.meta.url);

let compiler = null;
let sqlite3 = null;

async function readFile(path) {
  const res = await fetch(new URL(path, base));
  if (!res.ok) throw new Error(`could not load ${path} (${res.status})`);
  return new Uint8Array(await res.arrayBuffer());
}

function status(engine, state, detail) {
  postMessage({ type: "status", engine, state, detail });
}

async function loadSqlite() {
  status("sqlite", "loading");
  sqlite3 = await sqlite3InitModule({ print: () => {}, printErr: () => {} });
  status("sqlite", "ready", sqlite3.version.libVersion);
}

async function loadPython() {
  status("python", "loading");
  const { loadPyodide } = await import(PYODIDE + "pyodide.mjs");
  const pyodide = await loadPyodide({ indexURL: PYODIDE });
  compiler = await createCompiler(pyodide, readFile);
  status("python", "ready", pyodide.version);
}

const ready = Promise.all([
  loadSqlite().catch((e) => {
    status("sqlite", "error", String(e.message || e));
    throw e;
  }),
  loadPython().catch((e) => {
    status("python", "error", String(e.message || e));
    throw e;
  }),
]);
ready.catch(() => {});

const handlers = {
  async inspect({ bytes }) {
    await ready;
    return compiler.inspect(bytes);
  },
  async compile({ bytes, spec }) {
    await ready;
    return compiler.compile(bytes, spec);
  },
  async native({ bytes, spec }) {
    return runNative(bytes, spec);
  },
  async sql({ sql }) {
    await ready;
    return runSql(sqlite3, sql);
  },
};

onmessage = async (event) => {
  const { id, type, payload } = event.data;
  try {
    const result = await handlers[type](payload);
    postMessage({ id, ok: true, result });
  } catch (e) {
    postMessage({ id, ok: false, error: String(e && e.message ? e.message : e) });
  }
};
