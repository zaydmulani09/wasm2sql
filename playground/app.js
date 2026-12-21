import { EXAMPLES } from "./examples.js";
import { encodeInput, toBase64, sameResult, displayOutput, isBytesOutput, formatValue } from "./core.js";

const $ = (id) => document.getElementById(id);
const LINE = 20;
const MAX_COLS = 1200;
const KEYWORDS = new Set(
  "WITH RECURSIVE SELECT FROM WHERE UNION ALL CASE WHEN THEN ELSE END AS AND OR NOT CAST BLOB TEXT INTEGER JOIN ON ORDER BY DESC ASC IS NULL IN".split(" "),
);

const state = {
  bytes: null,
  name: "",
  info: null,
  example: null,
  format: "text",
  compiled: null,
  dirty: true,
  busy: false,
  token: 0,
  lines: [],
  sqlText: "",
};

let worker = null;
let nextId = 1;
const pending = new Map();

function startWorker() {
  worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
  worker.onmessage = (event) => {
    const msg = event.data;
    if (msg.type === "status") return setEngine(msg.engine, msg.state, msg.detail);
    const p = pending.get(msg.id);
    if (!p) return;
    pending.delete(msg.id);
    msg.ok ? p.resolve(msg.result) : p.reject(new Error(msg.error));
  };
  worker.onerror = (event) => {
    setEngine("python", "error", event.message || "worker failed");
    setEngine("sqlite", "error", event.message || "worker failed");
  };
}

function call(type, payload) {
  return new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, type, payload });
  });
}

function restartWorker() {
  worker.terminate();
  for (const p of pending.values()) p.reject(new Error("stopped"));
  pending.clear();
  setEngine("python", "loading");
  setEngine("sqlite", "loading");
  startWorker();
}

function setEngine(engine, st, detail) {
  const el = document.querySelector(`.engine[data-engine="${engine}"]`);
  el.dataset.state = st;
  const label = el.querySelector("span");
  if (st === "ready") label.textContent = engine === "sqlite" ? detail : "Pyodide " + detail;
  else if (st === "error") label.textContent = "failed";
  else label.textContent = "loading";
  el.title = detail || "";
  if (st === "error") showError(`${engine === "sqlite" ? "SQLite" : "The compiler"} could not load: ${detail}`);
  if (engine === "sqlite" && st === "ready") $("r-sql-sub").textContent = `SQLite ${detail} in WebAssembly`;
}

function showError(text) {
  $("call-error").textContent = text || "";
}

function fmtBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
}

function fmtMs(ms) {
  if (ms < 1) return `${ms.toFixed(2)} ms`;
  if (ms < 1000) return `${ms.toFixed(ms < 10 ? 1 : 0)} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

function fmtInt(n) {
  return Number(n).toLocaleString("en-US");
}

function renderExamples() {
  const box = $("examples");
  for (const ex of EXAMPLES) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "example";
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", "false");
    b.dataset.id = ex.id;
    b.innerHTML = `<b></b><span></span>`;
    b.querySelector("b").textContent = ex.title;
    b.querySelector("span").textContent = ex.source;
    b.addEventListener("click", () => selectExample(ex));
    box.appendChild(b);
  }
}

function markSelected(id) {
  for (const b of document.querySelectorAll(".example")) b.setAttribute("aria-checked", String(b.dataset.id === id));
  $("drop").setAttribute("aria-checked", String(id === null));
}

async function selectExample(ex) {
  if (state.busy) return;
  const token = ++state.token;
  setControlsEnabled(false);
  markSelected(ex.id);
  state.example = ex;
  showError("");
  try {
    const res = await fetch("examples/" + ex.file);
    if (!res.ok) throw new Error(`could not load ${ex.file}`);
    const bytes = new Uint8Array(await res.arrayBuffer());
    if (token !== state.token) return;
    await loadModule(bytes, ex.file, ex, token);
  } catch (e) {
    showError(e.message);
    setControlsEnabled(!!state.info);
  }
}

async function loadModule(bytes, name, ex, token) {
  state.bytes = bytes;
  state.name = name;
  state.info = null;
  $("module-info").innerHTML = `<b></b> · ${fmtBytes(bytes.length)} · reading exports`;
  $("module-info").querySelector("b").textContent = name;
  setControlsEnabled(false);
  const info = await call("inspect", { bytes });
  if (token !== state.token) return;
  state.info = info;
  const nf = info.funcs.length;
  const imports = info.imports.length ? ` · imports ${info.imports.map((i) => i.split(".")[1]).join(", ")}` : "";
  $("module-info").innerHTML = `<b></b> · ${fmtBytes(bytes.length)} · ${nf} exported function${nf === 1 ? "" : "s"}${imports}`;
  $("module-info").querySelector("b").textContent = name;
  if (!nf) throw new Error("this module exports no functions");
  const sel = $("export");
  sel.innerHTML = "";
  for (const f of info.funcs) {
    const o = document.createElement("option");
    o.value = f.name;
    o.textContent = `${f.name}(${f.params.join(", ")})${f.results.length ? " → " + f.results.join(", ") : ""}`;
    sel.appendChild(o);
  }
  const chosen = ex ? ex.export : (info.funcs.find((f) => !f.name.startsWith("_initialize")) || info.funcs[0]).name;
  sel.value = chosen;
  applyExport(ex);
  setControlsEnabled(true);
  resetOutputs();
}

function currentFunc() {
  return state.info.funcs.find((f) => f.name === $("export").value);
}

function applyExport(ex) {
  const f = currentFunc();
  const modeSel = $("input-mode");
  modeSel.innerHTML = "";
  const addOpt = (value, text) => {
    const o = document.createElement("option");
    o.value = value;
    o.textContent = text;
    modeSel.appendChild(o);
  };
  addOpt("", f.params.length ? "Integer arguments" : "No arguments");
  const bufferable = f.params.length === 1 || f.params.length === 2;
  if (bufferable) for (const g of state.info.globals) addOpt(g.name, `Bytes copied to ${g.name} (address ${g.value})`);
  let mode = "";
  if (ex) mode = ex.buffer || "";
  else if (bufferable && state.info.globals.length) {
    const g = state.info.globals.find((x) => x.name === "BUF") || state.info.globals[0];
    mode = g.name;
  }
  modeSel.value = mode;
  renderArgs(f, ex ? ex.args : null);
  if (ex) {
    setFormat(ex.format || "text");
    $("input").value = ex.input || "";
    $("output").value = ex.output;
  } else {
    $("input").value = "";
    setFormat("text");
    const usesStdout = state.info.imports.some((i) => i.endsWith(".fd_write"));
    $("output").value = mode ? "text" : usesStdout ? "stdout" : f.results.length ? "int" : "stdout";
  }
  updateInputVisibility();
  markDirty();
}

function renderArgs(f, values) {
  const box = $("args");
  box.innerHTML = "";
  if (!f.params.length) {
    box.innerHTML = `<span class="none">This function takes no arguments.</span>`;
    return;
  }
  f.params.forEach((t, i) => {
    const row = document.createElement("label");
    row.className = "arg";
    row.innerHTML = `<span></span><input type="text" inputmode="decimal" spellcheck="false" autocomplete="off">`;
    row.querySelector("span").textContent = `${t} #${i}`;
    const input = row.querySelector("input");
    input.value = values && values[i] !== undefined ? values[i] : "0";
    input.addEventListener("input", markDirty);
    box.appendChild(row);
  });
}

function updateInputVisibility() {
  const buffered = !!$("input-mode").value;
  $("args-field").hidden = buffered;
  $("buffer-field").hidden = !buffered;
  for (const o of $("output").options) o.disabled = !buffered && isBytesOutput(o.value);
  if (!buffered && isBytesOutput($("output").value)) $("output").value = "int";
  updateInputInfo();
}

function setFormat(fmt) {
  state.format = fmt;
  for (const b of $("format").querySelectorAll("button")) b.setAttribute("aria-checked", String(b.dataset.format === fmt));
  updateInputInfo();
}

function readInput() {
  return encodeInput(state.format, $("input").value);
}

function updateInputInfo() {
  const el = $("input-info");
  try {
    const n = readInput().length;
    el.textContent = `${fmtInt(n)} byte${n === 1 ? "" : "s"}`;
    el.classList.remove("bad");
  } catch (e) {
    el.textContent = e.message;
    el.classList.add("bad");
  }
}

function buildSpec() {
  const f = currentFunc();
  const buffer = $("input-mode").value || null;
  const args = buffer ? [] : [...$("args").querySelectorAll("input")].map((i) => i.value.trim());
  return {
    export: f.name,
    args,
    buffer,
    input: buffer ? readInput() : null,
    output: $("output").value,
    bounds: $("bounds").checked,
    params: f.params,
    results: f.results,
  };
}

function setControlsEnabled(on) {
  for (const id of ["export", "input-mode", "output", "compile", "run"]) $(id).disabled = !on;
}

function markDirty() {
  state.dirty = true;
  if (state.compiled) $("code-note").textContent = "The inputs changed since this query was compiled. Run compiles it again.";
}

function resetOutputs() {
  state.compiled = null;
  setSql(null);
  clearResults("Run the module to compare the query with native WebAssembly.");
}

function setBusy(btn, on) {
  btn.classList.toggle("busy", on);
}

async function compile() {
  if (!state.info || state.busy) return null;
  showError("");
  let spec;
  try {
    spec = buildSpec();
  } catch (e) {
    showError(e.message);
    return null;
  }
  state.busy = true;
  setBusy($("compile"), true);
  try {
    const res = await call("compile", { bytes: state.bytes, spec });
    state.compiled = { res, spec };
    state.dirty = false;
    setSql(res);
    return state.compiled;
  } catch (e) {
    showError(e.message);
    return null;
  } finally {
    state.busy = false;
    setBusy($("compile"), false);
  }
}

async function run() {
  if (!state.info || state.busy) return;
  let compiled = state.compiled;
  if (!compiled || state.dirty) compiled = await compile();
  if (!compiled) return;
  const { res, spec } = compiled;
  state.busy = true;
  setBusy($("run"), true);
  $("stop").hidden = false;
  clearResults("Running natively, then in SQLite…");
  $("r-native-value").textContent = "running…";
  $("r-sql-value").textContent = "waiting…";
  let native = null;
  let sql = null;
  try {
    native = await call("native", { bytes: state.bytes, spec: { ...spec, buffer: res.buffer } });
    showResult("native", native, spec);
  } catch (e) {
    native = { error: e.message };
    showFailure("native", e.message === "stopped" ? "Stopped." : e.message);
  }
  if (native.error === "stopped") {
    showFailure("sql", "Stopped.");
    state.busy = false;
    setBusy($("run"), false);
    $("stop").hidden = true;
    $("verdict").textContent = "Stopped.";
    return;
  }
  const started = performance.now();
  $("r-sql-value").textContent = "running the query…";
  const ticker = setInterval(() => {
    $("r-sql-time").textContent = fmtMs(performance.now() - started);
  }, 100);
  try {
    sql = await call("sql", { sql: res.sql });
    showResult("sql", sql, spec);
  } catch (e) {
    sql = { error: e.message };
    if (e.message === "stopped") {
      showFailure("sql", "Stopped.");
      $("r-sql-time").textContent = fmtMs(performance.now() - started);
    } else showFailure("sql", e.message);
  } finally {
    clearInterval(ticker);
    state.busy = false;
    setBusy($("run"), false);
    $("stop").hidden = true;
  }
  verdict(native, sql, spec);
}

function stop() {
  restartWorker();
}

function clearResults(msg) {
  const v = $("verdict");
  v.dataset.state = "idle";
  v.textContent = msg;
  for (const side of ["sql", "native"]) {
    const el = $(`r-${side}-value`);
    el.textContent = "";
    el.className = "value wait";
    $(`r-${side}-time`).textContent = "-";
    $(`r-${side}-ret`).textContent = "-";
  }
  $("r-sql-steps").textContent = "-";
}

function showResult(side, r, spec) {
  const el = $(`r-${side}-value`);
  el.className = "value";
  let text = displayOutput(r, spec.output, spec.results);
  if (spec.output !== "stdout" && r.stdout) text += `\n\nstdout:\n${r.stdout}`;
  el.textContent = text === "" ? "(empty)" : text;
  $(`r-${side}-time`).textContent = fmtMs(r.ms);
  $(`r-${side}-ret`).textContent = r.results.length ? r.results.map((v, i) => formatValue(spec.results[i], v).split(" ")[0]).join(", ") : "nothing";
  if (side === "sql") {
    $("r-sql-steps").textContent = fmtInt(r.steps);
    if (!r.finished) el.textContent = `The query stopped after ${fmtInt(r.steps)} steps without finishing.`;
  }
}

function showFailure(side, message) {
  const el = $(`r-${side}-value`);
  el.className = "value err";
  el.textContent = message;
}

function verdict(native, sql, spec) {
  const v = $("verdict");
  if (sql.error && native.error) {
    const both = /trap|unreachable|out of bounds|divide|overflow|null|signature|RuntimeError/i;
    if (both.test(sql.error) && both.test(native.error)) {
      v.dataset.state = "match";
      v.textContent = "Both trapped: the query raised a wasm trap where the native engine raised a runtime error.";
    } else {
      v.dataset.state = "error";
      v.textContent = "Both sides failed.";
    }
    return;
  }
  if (sql.error || native.error) {
    v.dataset.state = "error";
    v.textContent = sql.error ? "The query failed while the native run finished." : "The native run failed while the query finished.";
    return;
  }
  if (sameResult(sql, native, spec.output)) {
    v.dataset.state = "match";
    v.textContent = `Same result from the SQL query and from native WebAssembly (${fmtInt(sql.steps)} query steps).`;
  } else {
    v.dataset.state = "mismatch";
    v.textContent = "The SQL query and native WebAssembly gave different results.";
  }
}

function setSql(res) {
  const code = $("code");
  if (!res) {
    state.lines = [];
    state.sqlText = "";
    code.classList.remove("has-sql");
    $("code-inner").style.height = "0px";
    $("code-lines").innerHTML = "";
    for (const id of ["s-size", "s-lines", "s-states", "s-regs", "s-time"]) $(id).textContent = "-";
    $("copy").disabled = $("download").disabled = true;
    $("code-note").textContent = "";
    return;
  }
  state.sqlText = res.sql;
  state.lines = res.sql.replace(/\n$/, "").split("\n");
  let longest = 0;
  let cut = 0;
  for (const l of state.lines) {
    longest = Math.max(longest, Math.min(l.length, MAX_COLS));
    if (l.length > MAX_COLS) cut++;
  }
  code.classList.add("has-sql");
  code.scrollTop = 0;
  code.scrollLeft = 0;
  const inner = $("code-inner");
  inner.style.height = `${state.lines.length * LINE + 16}px`;
  inner.style.width = `calc(${longest + 18}ch + 96px)`;
  $("s-size").textContent = fmtBytes(new TextEncoder().encode(res.sql).length);
  $("s-lines").textContent = fmtInt(state.lines.length);
  $("s-states").textContent = fmtInt(res.states);
  $("s-regs").textContent = fmtInt(res.registers);
  $("s-time").textContent = fmtMs(res.seconds * 1000);
  $("copy").disabled = $("download").disabled = false;
  const notes = [];
  if (cut) notes.push(`${fmtInt(cut)} long line${cut === 1 ? " is" : "s are"} shortened in this view; Copy and Download give the full query.`);
  for (const w of res.warnings) notes.push(w);
  $("code-note").textContent = notes.join(" ");
  renderCode();
}

function escapeHtml(s) {
  return s.replace(/[&<>]/g, (c) => (c === "&" ? "&amp;" : c === "<" ? "&lt;" : "&gt;"));
}

function highlight(line) {
  const re = /(X'[0-9A-Fa-f]*'?)|('(?:[^']|'')*'?)|(\b\d+\b)|([A-Za-z_][A-Za-z0-9_]*)/g;
  let out = "";
  let last = 0;
  let m;
  while ((m = re.exec(line))) {
    out += escapeHtml(line.slice(last, m.index));
    const t = escapeHtml(m[0]);
    if (m[1]) out += `<span class="x">${t}</span>`;
    else if (m[2]) out += `<span class="s">${t}</span>`;
    else if (m[3]) out += `<span class="n">${t}</span>`;
    else if (KEYWORDS.has(m[4])) out += `<span class="k">${t}</span>`;
    else out += t;
    last = re.lastIndex;
  }
  return out + escapeHtml(line.slice(last));
}

let renderQueued = false;
function renderCode() {
  renderQueued = false;
  const code = $("code");
  const n = state.lines.length;
  if (!n) return;
  const first = Math.max(0, Math.floor(code.scrollTop / LINE) - 20);
  const last = Math.min(n, Math.ceil((code.scrollTop + code.clientHeight) / LINE) + 20);
  let html = "";
  for (let i = first; i < last; i++) {
    const l = state.lines[i];
    const shown = l.length > MAX_COLS ? l.slice(0, MAX_COLS) : l;
    const more = l.length > MAX_COLS ? `<span class="cut"> … ${fmtInt(l.length - MAX_COLS)} more characters</span>` : "";
    html += `<div class="ln"><i>${i + 1}</i><span>${highlight(shown)}${more}</span></div>`;
  }
  const box = $("code-lines");
  box.style.transform = `translateY(${first * LINE + 8}px)`;
  box.innerHTML = html;
}

function queueRender() {
  if (!renderQueued) {
    renderQueued = true;
    requestAnimationFrame(renderCode);
  }
}

async function copySql() {
  try {
    await navigator.clipboard.writeText(state.sqlText);
    flash($("copy"), "Copied");
  } catch {
    flash($("copy"), "Copy failed");
  }
}

function flash(btn, text) {
  const old = btn.textContent;
  btn.textContent = text;
  setTimeout(() => (btn.textContent = old), 1400);
}

function downloadSql() {
  const blob = new Blob([state.sqlText], { type: "application/sql" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${state.name.replace(/\.wasm$/, "")}_${state.compiled.spec.export}.sql`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

async function uploadModule(file) {
  if (!file || state.busy) return;
  const token = ++state.token;
  setControlsEnabled(false);
  markSelected(null);
  state.example = null;
  showError("");
  try {
    const bytes = new Uint8Array(await file.arrayBuffer());
    if (token !== state.token) return;
    await loadModule(bytes, file.name, null, token);
  } catch (e) {
    showError(e.message);
    setControlsEnabled(!!state.info);
  }
}

function bind() {
  $("theme").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("w2s-theme", next);
  });
  $("export").addEventListener("change", () => {
    const ex = state.example && state.example.export === $("export").value ? state.example : null;
    applyExport(ex);
    resetOutputs();
  });
  $("input-mode").addEventListener("change", () => {
    if ($("input-mode").value && $("output").value === "int") $("output").value = "text";
    updateInputVisibility();
    markDirty();
  });
  $("output").addEventListener("change", markDirty);
  $("bounds").addEventListener("change", markDirty);
  $("input").addEventListener("input", () => {
    updateInputInfo();
    markDirty();
  });
  for (const b of $("format").querySelectorAll("button")) {
    b.addEventListener("click", () => {
      setFormat(b.dataset.format);
      markDirty();
    });
  }
  $("input-file").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const bytes = new Uint8Array(await file.arrayBuffer());
    setFormat("base64");
    $("input").value = toBase64(bytes);
    updateInputInfo();
    markDirty();
    e.target.value = "";
  });
  $("upload").addEventListener("change", (e) => {
    uploadModule(e.target.files[0]);
    e.target.value = "";
  });
  const drop = $("drop");
  drop.addEventListener("dragover", (e) => {
    e.preventDefault();
    drop.classList.add("over");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    uploadModule(e.dataTransfer.files[0]);
  });
  $("compile").addEventListener("click", compile);
  $("run").addEventListener("click", run);
  $("stop").addEventListener("click", stop);
  $("copy").addEventListener("click", copySql);
  $("download").addEventListener("click", downloadSql);
  $("code").addEventListener("scroll", queueRender, { passive: true });
  window.addEventListener("resize", queueRender);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      run();
    }
  });
}

startWorker();
renderExamples();
bind();
setControlsEnabled(false);
const initial = EXAMPLES.find((x) => x.id === new URLSearchParams(location.search).get("example")) || EXAMPLES[0];
selectExample(initial);
