import argparse
import gzip
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from wasm2sql import api
from wasm2sql.assemble import build
from wasm2sql.runner import connect

W = os.path.join(ROOT, "examples", "wasm")
LISP = open(os.path.join(ROOT, "examples", "c", "demo.lisp"), "rb").read()
TEXT = b"".join(b"line %d of a small log file, status ok\n" % i for i in range(60))

PROGRAMS = [
    ("SHA-256 of 1 KiB (Rust sha2)", "sha256.wasm", "sha256_hex", bytes(range(256)) * 4, "text"),
    ("base64 of 768 bytes (Rust base64)", "base64.wasm", "b64encode", bytes(range(256)) * 3, "text"),
    ("CRC32 of 1 KiB (C)", "crc32.wasm", "crc32", bytes(range(256)) * 4, "int"),
    ("printf demo (C, WASI)", "hello.wasm", "_start", None, "stdout"),
    ("gunzip 2.4 KiB of text (Rust miniz_oxide)", "inflate.wasm", "gunzip", gzip.compress(TEXT, 9), "text"),
    ("Lisp: fib 0..9, fact 20 (C interpreter)", "lisp.wasm", "run", LISP, "stdout"),
]


def run(db, prog):
    name, wasm, export, data, out = prog
    m = api.load(os.path.join(W, wasm))
    t0 = time.perf_counter()
    c = api.compile_module(m, export, db.name)
    kw = {}
    if data is not None:
        kw = dict(input_sql=c.d.blob_lit(data), buf=api.resolve_buffer(m, "BUF"))
    sql = build(c, out=out, raw=True, **kw)
    t1 = time.perf_counter()
    cols, rows = db.query(sql)
    t2 = time.perf_counter()
    steps = int(dict(zip(cols, rows[0]))["steps"])
    return dict(compile=t1 - t0, wall=t2 - t1, steps=steps, sql=len(sql))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="sqlite,postgres,duckdb")
    ap.add_argument("--only", default=None)
    args = ap.parse_args()
    dbs = args.db.split(",")
    lines = ["| program | database | steps | wall time | steps/s | SQL size |", "|---|---|---:|---:|---:|---:|"]
    for prog in PROGRAMS:
        if args.only and args.only not in prog[0]:
            continue
        for name in dbs:
            db = connect(name)
            r = run(db, prog)
            db.close()
            line = "| %s | %s | %d | %.2f s | %.0f | %d KB |" % (prog[0], name, r["steps"], r["wall"], r["steps"] / r["wall"], r["sql"] // 1024)
            print(line, flush=True)
            lines.append(line)
    print()
    print("\n".join(lines))


if __name__ == "__main__":
    main()
