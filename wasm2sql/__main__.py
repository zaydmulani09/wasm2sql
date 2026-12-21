import argparse
import os
import struct
import sys
import time

from . import api
from .compiler import Options, CompileError
from .assemble import build, function_sql
from .runner import connect, DBError
from .wasm import WasmError


def common_args(p):
    p.add_argument("module", help="path to a .wasm file")
    p.add_argument("--export", "-e", required=True, help="exported function to call")
    p.add_argument("--buffer", help="address (number or exported global) where an input blob is placed")
    p.add_argument("--input", choices=["blob", "text"], default=None, help="how the input argument is given")
    p.add_argument("--output", choices=["int", "stdout", "chunks", "blob", "text", "hex", "none"], default=None)
    p.add_argument("--stream", action="store_true",
                   help="keep only the bytes written in each step in the row, so long outputs stay cheap (sqlite, postgres)")
    p.add_argument("--no-bounds-checks", action="store_true", help="skip memory bounds checks (faster)")
    p.add_argument("--readonly-data", action="store_true",
                   help="keep the lowest data segment (.rodata) and everything below it out of the per-row memory; writes there trap")
    p.add_argument("--max-pages", type=int, default=None, help="limit memory.grow to this many pages")
    p.add_argument("--max-steps", type=int, default=None, help="stop after this many steps")
    p.add_argument("--stdin-text", help="text the program reads from stdin (WASI fd_read)")
    p.add_argument("--stdin-file", help="file whose bytes the program reads from stdin (WASI fd_read)")


def stdin_of(args):
    if args.stdin_file is not None:
        with open(args.stdin_file, "rb") as f:
            return f.read()
    if args.stdin_text is not None:
        return args.stdin_text.encode()
    return None


def default_output(args, c):
    if args.output:
        return args.output
    if args.buffer is not None:
        return "text"
    if c.uses_out:
        return "stdout"
    return "int" if c.target.results else "none"


def parse_value(t, s):
    if t in ("f32", "f64"):
        if t == "f32":
            return struct.unpack("<i", struct.pack("<f", float(s)))[0]
        return struct.unpack("<q", struct.pack("<d", float(s)))[0]
    return int(s, 0)


def opts_from(args):
    if args.output == "chunks" and not args.stream:
        raise ValueError("--output chunks needs --stream")
    return Options(bounds=not args.no_bounds_checks, max_pages=args.max_pages, stream=args.stream, rodata=args.readonly_data)


def cmd_compile(argv):
    p = argparse.ArgumentParser(prog="wasm2sql", description="Compile a WebAssembly function into one SQL query.")
    common_args(p)
    p.add_argument("--dialect", "-d", choices=["sqlite", "duckdb", "postgres"], default="sqlite")
    p.add_argument("--args", nargs="*", default=[], help="literal arguments baked into the query")
    p.add_argument("--input-text", help="literal text input baked into the query (with --buffer)")
    p.add_argument("--function", metavar="NAME", help="wrap the query as a function (Postgres), macro (DuckDB) or view (SQLite)")
    p.add_argument("-o", "--out", help="output file (default stdout)")
    args = p.parse_args(argv)
    module = api.load(args.module)
    c = api.compile_module(module, args.export, args.dialect, opts_from(args))
    out = default_output(args, c)
    buf = api.resolve_buffer(module, args.buffer)
    if args.function:
        sql = function_sql(c, args.function, buf=buf, out=out, input_kind=args.input or "blob")
    else:
        input_sql = None
        if args.input_text is not None:
            input_sql = "'%s'" % args.input_text.replace("'", "''")
            kind = "text"
        else:
            kind = args.input or "blob"
        vals = [parse_value(t, v) for t, v in zip(c.target.params, args.args)]
        sql = build(c, args=vals, input_sql=input_sql, input_kind=kind, buf=buf, out=out, max_steps=args.max_steps,
                    stdin=stdin_of(args))
    sql += ";\n"
    for w in c.warnings:
        print("warning: " + w, file=sys.stderr)
    if args.out:
        with open(args.out, "w") as f:
            f.write(sql)
        print("wrote %s: %d bytes of SQL, %d machine states, %d registers" % (
            args.out, len(sql), len(c.segs), c.nregs), file=sys.stderr)
    else:
        sys.stdout.write(sql)
    return 0


def cmd_run(argv):
    p = argparse.ArgumentParser(prog="wasm2sql run", description="Compile and run a function inside a database.")
    common_args(p)
    p.add_argument("--db", choices=["sqlite", "duckdb", "postgres"], default="sqlite")
    p.add_argument("--args", nargs="*", default=[])
    p.add_argument("--input-text", help="text placed in the buffer")
    p.add_argument("--input-file", help="file whose bytes are placed in the buffer")
    p.add_argument("--pg", default=None, help="Postgres connection string (or set WASM2SQL_PG)")
    p.add_argument("--stats", action="store_true", help="print steps and timing")
    args = p.parse_args(argv)
    module = api.load(args.module)
    t0 = time.perf_counter()
    c = api.compile_module(module, args.export, args.db, opts_from(args))
    out = default_output(args, c)
    buf = api.resolve_buffer(module, args.buffer)
    input_sql = None
    kind = args.input or "blob"
    if args.input_text is not None:
        input_sql = "'%s'" % args.input_text.replace("'", "''")
        kind = "text"
    elif args.input_file is not None:
        with open(args.input_file, "rb") as f:
            data = f.read()
        input_sql = c.d.blob_lit(data)
        kind = "blob"
    vals = [parse_value(t, v) for t, v in zip(c.target.params, args.args)]
    sql = build(c, args=vals, input_sql=input_sql, input_kind=kind, buf=buf, out=out, raw=True,
                max_steps=args.max_steps, stdin=stdin_of(args))
    t1 = time.perf_counter()
    db = connect(args.db, args.pg)
    t2 = time.perf_counter()
    cols, rows = db.query(sql)
    t3 = time.perf_counter()
    if not rows:
        print("no result", file=sys.stderr)
        return 1
    row = dict(zip(cols, rows[0]))
    if row.get("pc") is not None and int(row["pc"]) >= 0:
        print("stopped after %s steps without finishing" % row["steps"], file=sys.stderr)
        return 2
    so = row.get("stdout")
    if isinstance(so, (bytes, bytearray, memoryview)):
        so = bytes(so).decode("utf-8", "replace")
    if out in ("stdout", "chunks") or so:
        sys.stdout.write(so or "")
    if out in ("blob", "text", "hex"):
        v = row.get("output")
        if isinstance(v, (bytes, bytearray, memoryview)):
            v = bytes(v).hex() if out == "hex" else bytes(v).decode("utf-8", "replace")
        print(v)
    elif out == "int":
        res = [row[k] for k in cols if k.startswith("result")]
        print(" ".join(str(r) for r in res))
    if args.stats:
        steps = int(row["steps"])
        print("%s: %d steps in %.3fs (%.0f steps/s), compile %.3fs, %d bytes of SQL" % (
            args.db, steps, t3 - t2, steps / max(t3 - t2, 1e-9), t1 - t0, len(sql)), file=sys.stderr)
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv and argv[0] == "run":
            return cmd_run(argv[1:])
        return cmd_compile(argv)
    except (CompileError, WasmError, DBError, ValueError) as e:
        print("wasm2sql: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
