const decoder = new TextDecoder();
const encoder = new TextEncoder();

export async function createCompiler(pyodide, readFile) {
  const manifest = JSON.parse(decoder.decode(await readFile("py/manifest.json")));
  pyodide.FS.mkdirTree("/w2s/wasm2sql");
  const blobs = await Promise.all(manifest.files.map((f) => readFile("py/wasm2sql/" + f)));
  manifest.files.forEach((f, i) => pyodide.FS.writeFile("/w2s/wasm2sql/" + f, blobs[i]));
  pyodide.FS.writeFile("/w2s/playground.py", await readFile("playground.py"));
  pyodide.runPython("import sys\nif '/w2s' not in sys.path: sys.path.insert(0, '/w2s')");
  const mod = pyodide.pyimport("playground");
  const call = (name, ...args) => {
    const pyArgs = args.map((a) => (a instanceof Uint8Array ? pyodide.toPy(a) : a));
    try {
      return JSON.parse(mod[name](...pyArgs));
    } catch (e) {
      throw new Error(pythonMessage(e));
    } finally {
      pyArgs.forEach((a) => a && typeof a.destroy === "function" && a.destroy());
    }
  };
  return {
    inspect: (bytes) => call("inspect", bytes),
    compile: (bytes, spec) =>
      call(
        "compile_sql",
        bytes,
        spec.export,
        pyodide.toPy(spec.args || []),
        spec.buffer || null,
        spec.buffer ? spec.input || new Uint8Array() : null,
        isBytesOutput(spec.output) ? "blob" : "int",
        spec.bounds !== false,
      ),
  };
}

function pythonMessage(e) {
  const text = String(e && e.message ? e.message : e).trim();
  const lines = text.split("\n").filter((l) => l.trim());
  const last = lines[lines.length - 1] || text;
  return last.replace(/^[\w.]*(Error|Exception):\s*/, "");
}

export function isBytesOutput(output) {
  return output === "text" || output === "hex";
}

function toBigIntString(v) {
  if (v === null || v === undefined) return null;
  if (typeof v === "bigint") return v.toString();
  if (typeof v === "number") return BigInt(Math.trunc(v)).toString();
  return BigInt(v).toString();
}

export function runSql(sqlite3, sql) {
  const db = new sqlite3.oo1.DB(":memory:");
  try {
    const t0 = performance.now();
    const rows = db.exec({ sql, rowMode: "object", returnValue: "resultRows" });
    const ms = performance.now() - t0;
    if (!rows.length) throw new Error("the query returned no rows");
    const row = rows[rows.length - 1];
    const results = Object.keys(row)
      .filter((k) => k.startsWith("result"))
      .map((k) => toBigIntString(row[k]));
    const finished = Number(row.pc) < 0;
    return {
      ms,
      steps: Number(row.steps),
      finished,
      results,
      stdout: row.stdout || "",
      output: row.output === undefined || row.output === null ? null : asBytes(row.output),
      version: sqlite3.version ? sqlite3.version.libVersion : "",
    };
  } finally {
    db.close();
  }
}

function asBytes(v) {
  if (v instanceof Uint8Array) return v;
  if (typeof v === "string") return encoder.encode(v);
  return new Uint8Array(v);
}

class Exit {
  constructor(code) {
    this.code = code;
  }
}

const WASI_MODULES = new Set(["wasi_snapshot_preview1", "wasi_unstable"]);

function wasiImports(state) {
  const view = () => new DataView(state.memory.buffer);
  const zero = (...ptrs) => {
    const v = view();
    for (const p of ptrs) v.setUint32(p, 0, true);
  };
  return {
    fd_write(fd, iovs, n, nwritten) {
      const v = view();
      const mem = new Uint8Array(state.memory.buffer);
      let total = 0;
      for (let i = 0; i < n; i++) {
        const ptr = v.getUint32(iovs + i * 8, true);
        const len = v.getUint32(iovs + i * 8 + 4, true);
        state.out.push(mem.slice(ptr, ptr + len));
        total += len;
      }
      v.setUint32(nwritten, total, true);
      return 0;
    },
    proc_exit(code) {
      throw new Exit(code);
    },
    fd_close: () => 0,
    fd_seek: () => 70,
    fd_fdstat_get: () => 8,
    fd_prestat_get: () => 8,
    fd_prestat_dir_name: () => 8,
    fd_read(fd, iovs, n, nread) {
      zero(nread);
      return 0;
    },
    args_sizes_get(a, b) {
      zero(a, b);
      return 0;
    },
    environ_sizes_get(a, b) {
      zero(a, b);
      return 0;
    },
    args_get: () => 0,
    environ_get: () => 0,
    sched_yield: () => 0,
    clock_time_get(id, precision, ptr) {
      view().setBigInt64(ptr, 0n, true);
      return 0;
    },
    random_get(ptr, len) {
      new Uint8Array(state.memory.buffer, ptr, len).fill(0);
      return 0;
    },
  };
}

function nativeArg(type, text) {
  const s = String(text).trim();
  if (type === "i64") return BigInt.asIntN(64, BigInt(s));
  if (type === "f32" || type === "f64") return Number(s);
  return Number(BigInt.asIntN(32, BigInt(s)));
}

function nativeResult(type, v) {
  if (type === "i32") return String(v | 0);
  if (type === "i64") return BigInt.asIntN(64, BigInt(v)).toString();
  const dv = new DataView(new ArrayBuffer(8));
  if (type === "f32") {
    dv.setFloat32(0, v, true);
    return String(dv.getInt32(0, true));
  }
  dv.setFloat64(0, v, true);
  return dv.getBigInt64(0, true).toString();
}

export async function runNative(bytes, spec) {
  const module = await WebAssembly.compile(bytes);
  const state = { memory: null, out: [] };
  const shim = wasiImports(state);
  const imports = {};
  for (const imp of WebAssembly.Module.imports(module)) {
    if (imp.kind !== "function" || !WASI_MODULES.has(imp.module) || !(imp.name in shim)) {
      throw new Error(`unsupported import ${imp.module}.${imp.name}`);
    }
    imports[imp.module] = imports[imp.module] || {};
    imports[imp.module][imp.name] = shim[imp.name];
  }
  const instance = await WebAssembly.instantiate(module, imports);
  const ex = instance.exports;
  state.memory = Object.values(ex).find((v) => v instanceof WebAssembly.Memory) || null;
  const fn = ex[spec.export];
  if (typeof fn !== "function") throw new Error(`no exported function ${spec.export}`);
  let args;
  if (spec.buffer !== null && spec.buffer !== undefined) {
    const input = spec.input || new Uint8Array();
    const end = spec.buffer + input.length;
    if (!state.memory) throw new Error("the module exports no memory for the input");
    if (end > state.memory.buffer.byteLength) {
      state.memory.grow(Math.ceil((end - state.memory.buffer.byteLength) / 65536));
    }
    new Uint8Array(state.memory.buffer).set(input, spec.buffer);
    args = spec.params.length === 2 ? [spec.buffer, input.length] : [input.length];
  } else {
    args = spec.params.map((t, i) => nativeArg(t, spec.args[i]));
  }
  const t0 = performance.now();
  let raw;
  try {
    raw = fn(...args);
  } catch (e) {
    if (!(e instanceof Exit)) throw e;
    raw = undefined;
  }
  const ms = performance.now() - t0;
  const list = spec.results.length === 0 ? [] : spec.results.length === 1 ? [raw] : Array.from(raw || []);
  const results = list.map((v, i) => nativeResult(spec.results[i], v));
  let output = null;
  if (isBytesOutput(spec.output) && spec.buffer !== null && spec.buffer !== undefined) {
    const len = Number(BigInt.asUintN(32, BigInt(results[0] || 0)));
    output = new Uint8Array(state.memory.buffer).slice(spec.buffer, spec.buffer + len);
  }
  const total = state.out.reduce((n, b) => n + b.length, 0);
  const joined = new Uint8Array(total);
  let off = 0;
  for (const b of state.out) {
    joined.set(b, off);
    off += b.length;
  }
  return { ms, results, stdout: decoder.decode(joined), output };
}

export function toHex(bytes) {
  let s = "";
  for (const b of bytes) s += b.toString(16).padStart(2, "0");
  return s;
}

export function fromHex(text) {
  const clean = text.replace(/^0x/i, "").replace(/[\s,]/g, "");
  if (clean.length % 2 || /[^0-9a-f]/i.test(clean)) throw new Error("the input is not valid hex");
  const out = new Uint8Array(clean.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(clean.substr(i * 2, 2), 16);
  return out;
}

export function fromBase64(text) {
  const clean = text.replace(/\s/g, "");
  let bin;
  try {
    bin = atob(clean);
  } catch {
    throw new Error("the input is not valid base64");
  }
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function toBase64(bytes) {
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

export function encodeInput(format, text) {
  if (format === "hex") return fromHex(text);
  if (format === "base64") return fromBase64(text);
  return encoder.encode(text);
}

export function sameResult(a, b, output) {
  if (a.results.length !== b.results.length || a.results.some((v, i) => v !== b.results[i])) return false;
  if (a.stdout !== b.stdout) return false;
  if (isBytesOutput(output)) {
    if (!a.output || !b.output || a.output.length !== b.output.length) return false;
    for (let i = 0; i < a.output.length; i++) if (a.output[i] !== b.output[i]) return false;
  }
  return true;
}

export function formatValue(type, s) {
  if (s === null || s === undefined) return "";
  const dv = new DataView(new ArrayBuffer(8));
  if (type === "f32") {
    dv.setInt32(0, Number(s), true);
    return String(dv.getFloat32(0, true));
  }
  if (type === "f64") {
    dv.setBigInt64(0, BigInt(s), true);
    return String(dv.getFloat64(0, true));
  }
  if (type === "i32") {
    const u = Number(BigInt.asUintN(32, BigInt(s)));
    return `${s} (0x${u.toString(16).padStart(8, "0")})`;
  }
  return s;
}

export function displayOutput(r, output, results) {
  if (output === "stdout") return r.stdout;
  if (output === "text") return r.output ? decoder.decode(r.output) : "";
  if (output === "hex") return r.output ? toHex(r.output) : "";
  if (!results.length) return "(no return value)";
  return r.results.map((v, i) => formatValue(results[i], v)).join("\n");
}
