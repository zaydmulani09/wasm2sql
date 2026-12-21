import { test, before } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { gunzipSync, crc32 } from "node:zlib";
import { loadPyodide } from "pyodide";
import sqlite3InitModule from "@sqlite.org/sqlite-wasm";
import { createCompiler, runSql, runNative, encodeInput, sameResult, displayOutput } from "../core.js";
import { EXAMPLES } from "../examples.js";

const here = join(dirname(fileURLToPath(import.meta.url)), "..");
const readFile = async (p) => new Uint8Array(readFileSync(join(here, p)));

let compiler;
let sqlite3;

before(async () => {
  const pyodide = await loadPyodide();
  compiler = await createCompiler(pyodide, readFile);
  sqlite3 = await sqlite3InitModule({ print: () => {}, printErr: () => {} });
});

function spec(ex, exp) {
  return {
    export: ex.export,
    args: ex.args || [],
    buffer: ex.buffer || null,
    input: ex.buffer ? encodeInput(ex.format, ex.input) : null,
    output: ex.output,
    params: exp.params,
    results: exp.results,
  };
}

async function runExample(ex) {
  const bytes = await readFile("examples/" + ex.file);
  const info = compiler.inspect(bytes);
  const exp = info.funcs.find((f) => f.name === ex.export);
  assert.ok(exp, "export " + ex.export);
  const s = spec(ex, exp);
  const compiled = compiler.compile(bytes, s);
  assert.match(compiled.sql, /^WITH RECURSIVE s\(/);
  const sql = runSql(sqlite3, compiled.sql);
  const native = await runNative(bytes, { ...s, buffer: compiled.buffer });
  assert.ok(sql.finished);
  assert.ok(sql.steps > 0);
  assert.ok(sameResult(sql, native, ex.output), `${ex.id}: sql ${JSON.stringify(sql.results)} ${sql.stdout.slice(0, 80)} native ${JSON.stringify(native.results)} ${native.stdout.slice(0, 80)}`);
  return { sql, native, text: displayOutput(sql, ex.output, exp.results), input: s.input };
}

const expected = {
  sha256: (r) => assert.equal(r.text, createHash("sha256").update(r.input).digest("hex")),
  base64: (r) => assert.equal(r.text, Buffer.from(r.input).toString("base64")),
  crc32: (r) => assert.equal(Number(BigInt.asUintN(32, BigInt(r.sql.results[0]))), crc32(Buffer.from(r.input))),
  printf: (r) => assert.match(r.text, /^Hello from C, compiled to WebAssembly, running as one SQL query\.\n/),
  lisp: (r) => assert.equal(r.text, "=> 1307674368000\n=> (9 144 a)\n"),
  gunzip: (r) => assert.equal(r.text, gunzipSync(Buffer.from(r.input)).toString("utf8")),
  fib: (r) => assert.equal(r.sql.results[0], "102334155"),
};

for (const ex of EXAMPLES) {
  test(`${ex.id} gives the same result in SQLite wasm and native WebAssembly`, async () => {
    const r = await runExample(ex);
    expected[ex.id](r);
  });
}

test("i64 arguments and wrapping results match native", async () => {
  for (const n of ["20", "25", "-3"]) {
    const r = await runExample({ id: "fact", file: "fib.wasm", export: "fact", args: [n], output: "int" });
    if (n === "20") assert.equal(r.sql.results[0], "2432902008176640000");
  }
});

test("other exports of the bundled modules match native", async () => {
  const data = Buffer.from("WebAssembly inside a SQL query").toString("base64");
  const r = await runExample({ id: "b64decode", file: "base64.wasm", export: "b64decode", buffer: "BUF", format: "text", input: data, output: "text" });
  assert.equal(r.text, "WebAssembly inside a SQL query");
});

test("inspect lists exports, globals and imports", async () => {
  const info = compiler.inspect(await readFile("examples/hello.wasm"));
  assert.deepEqual(info.funcs.map((f) => f.name), ["_start"]);
  assert.ok(info.imports.includes("wasi_snapshot_preview1.fd_write"));
  const lisp = compiler.inspect(await readFile("examples/lisp.wasm"));
  assert.ok(lisp.globals.some((g) => g.name === "BUF"));
});

test("compile errors come back as plain messages", async () => {
  const bytes = await readFile("examples/fib.wasm");
  assert.throws(() => compiler.compile(bytes, { export: "nope", args: [], output: "int" }), (e) => !/Traceback/.test(e.message));
  assert.throws(() => compiler.inspect(new Uint8Array([1, 2, 3])));
});

test("a trap inside the query surfaces as an error, like the native trap", async () => {
  const bytes = new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 127, 3, 2, 1, 0, 7, 5, 1, 1, 102, 0, 0, 10, 5, 1, 3, 0, 0, 11]);
  const info = compiler.inspect(bytes);
  assert.deepEqual(info.funcs, [{ name: "f", params: [], results: ["i32"] }]);
  const compiled = compiler.compile(bytes, { export: "f", args: [], output: "int" });
  assert.throws(() => runSql(sqlite3, compiled.sql), /wasm trap/);
  await assert.rejects(runNative(bytes, { export: "f", args: [], params: [], results: ["i32"], output: "int" }), /unreachable/);
});

test("bundled copies match the package sources", () => {
  const root = join(here, "..");
  const files = JSON.parse(readFileSync(join(here, "py", "manifest.json"), "utf8")).files;
  const src = readdirSync(join(root, "wasm2sql")).filter((f) => f.endsWith(".py") || f.endsWith(".wasm")).sort();
  assert.deepEqual(files, src);
  for (const f of files) {
    assert.ok(readFileSync(join(root, "wasm2sql", f)).equals(readFileSync(join(here, "py", "wasm2sql", f))), f);
  }
  for (const f of readdirSync(join(root, "examples", "wasm"))) {
    assert.ok(readFileSync(join(root, "examples", "wasm", f)).equals(readFileSync(join(here, "examples", f))), f);
  }
});
