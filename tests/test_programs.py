import argparse
import base64
import gzip
import hashlib
import os
import sys
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import harness
from harness import ROOT, Native
from wasm2sql import api
from wasm2sql.assemble import build, function_sql
from wasm2sql.runner import connect

def wasm_path(name):
    return os.path.join(ROOT, "examples", "wasm", name)


def run_buffer(db, path, export, data, out="blob"):
    m = api.load(path)
    c = api.compile_module(m, export, db.name)
    buf = api.resolve_buffer(m, "BUF")
    sql = build(c, input_sql=c.d.blob_lit(data), buf=buf, out=out, raw=True)
    cols, rows = db.query(sql)
    row = dict(zip(cols, rows[0]))
    if out == "stdout":
        return row["stdout"].encode()
    v = row["output"]
    return bytes(v) if not isinstance(v, str) else v.encode()


def run_int(db, path, export, data):
    m = api.load(path)
    c = api.compile_module(m, export, db.name)
    buf = api.resolve_buffer(m, "BUF")
    sql = build(c, input_sql=c.d.blob_lit(data), buf=buf, out="int", raw=True)
    cols, rows = db.query(sql)
    return int(dict(zip(cols, rows[0]))["result"]) & 0xFFFFFFFF


def run_stdout(db, path, export):
    m = api.load(path)
    c = api.compile_module(m, export, db.name)
    sql = build(c, out="stdout", raw=True)
    cols, rows = db.query(sql)
    return dict(zip(cols, rows[0]))["stdout"].encode()


def native_stdout(path, export, data=None):
    with open(path, "rb") as f:
        nat = Native(f.read())
    if data is None:
        return nat.call(export, [])[2]
    wt = nat.wt
    store = wt.Store(nat.engine)
    linker = wt.Linker(nat.engine)
    linker.define_wasi()
    cfg = wt.WasiConfig()
    import tempfile
    out = tempfile.NamedTemporaryFile(delete=False)
    out.close()
    cfg.stdout_file = out.name
    store.set_wasi(cfg)
    inst = linker.instantiate(store, nat.module)
    ex = inst.exports(store)
    ex["memory"].write(store, data, ex["BUF"].value(store))
    ex["run"](store, len(data))
    with open(out.name, "rb") as fh:
        res = fh.read()
    os.unlink(out.name)
    return res


def run_stdin(db, path, data, stream=False):
    from wasm2sql.compiler import Options
    m = api.load(path)
    c = api.compile_module(m, "_start", db.name, Options(stream=stream))
    sql = build(c, out="stdout", raw=True, stdin=data)
    cols, rows = db.query(sql)
    v = dict(zip(cols, rows[0]))["stdout"]
    return bytes(v) if isinstance(v, (bytes, bytearray, memoryview)) else v.encode()


def run_stream_chunks(db, path):
    from wasm2sql.compiler import Options
    m = api.load(path)
    c = api.compile_module(m, "_start", db.name, Options(stream=True))
    cols, rows = db.query(build(c, out="chunks"))
    rows = sorted(rows, key=lambda r: int(r[0]))
    return b"".join(bytes(r[1]) for r in rows if r[1] is not None)


def native_stdin(path, data):
    import tempfile
    with open(path, "rb") as f:
        nat = Native(f.read())
    wt = nat.wt
    store = wt.Store(nat.engine)
    linker = wt.Linker(nat.engine)
    linker.define_wasi()
    cfg = wt.WasiConfig()
    out = tempfile.NamedTemporaryFile(delete=False)
    out.close()
    inp = tempfile.NamedTemporaryFile(delete=False)
    inp.write(data)
    inp.close()
    cfg.stdout_file = out.name
    cfg.stdin_file = inp.name
    store.set_wasi(cfg)
    inst = linker.instantiate(store, nat.module)
    try:
        inst.exports(store)["_start"](store)
    except wt.ExitTrap:
        pass
    with open(out.name, "rb") as fh:
        res = fh.read()
    os.unlink(out.name)
    os.unlink(inp.name)
    return res


def gunzip_table(db, data_rows):
    path = wasm_path("inflate.wasm")
    m = api.load(path)
    c = api.compile_module(m, "gunzip", db.name)
    sql = function_sql(c, "gunzip", buf=api.resolve_buffer(m, "BUF"), out="text")
    if db.name == "sqlite":
        db.conn.executescript(sql)
        db.conn.execute("DELETE FROM gunzip_args")
        for blob in data_rows:
            db.conn.execute("INSERT INTO gunzip_args(input) VALUES (?)", (blob,))
        return [r[0] for r in db.conn.execute("SELECT output FROM gunzip")]
    if db.name == "postgres":
        db.conn.execute(sql)
        db.conn.execute("DROP TABLE IF EXISTS w2s_blobs")
        db.conn.execute("CREATE TABLE w2s_blobs(id int, data bytea)")
        for i, blob in enumerate(data_rows):
            db.conn.execute("INSERT INTO w2s_blobs VALUES (%s, %s)", (i, blob))
        return [r[0] for r in db.conn.execute("SELECT gunzip(data) FROM w2s_blobs ORDER BY id").fetchall()]
    db.conn.execute(sql)
    db.conn.execute("DROP TABLE IF EXISTS w2s_blobs")
    db.conn.execute("CREATE TABLE w2s_blobs(id int, data blob)")
    for i, blob in enumerate(data_rows):
        db.conn.execute("INSERT INTO w2s_blobs VALUES (?, ?)", [i, blob])
    return [r[0] for r in db.conn.execute("SELECT gunzip(data) FROM w2s_blobs ORDER BY id").fetchall()]


TEXTS = [b"", b"abc", b"The quick brown fox jumps over the lazy dog", bytes(range(256)) * 3,
         b"wasm2sql " * 120]

LISP_SMALL = b"""(define (fact n) (if (= n 0) 1 (* n (fact (- n 1)))))
(fact 15)
(define (sq x) (* x x))
(list (sq 3) (sq 12) (car '(a b c)))
"""


CALC = b"1 + 2 * 3\n(4 + 5) * (6 - 1)\n7 / (3 - 3)\n2 * (3 + \n" + b"(" * 150 + b"1" + b")" * 150 + b" + x\n" + b"(" * 210 + b"1\n-8 * -8\n"


RO_WAT = """(module
 (memory 1)
 (data (i32.const 16) "\\01\\02\\03\\04hello world")
 (func (export "go") (param $a i32) (result i32)
   (memory.copy (i32.const 200) (i32.add (i32.const 16) (local.get $a)) (i32.const 4))
   (i32.store (i32.const 300) (i32.add (i32.load (i32.const 200)) (i32.load (i32.add (local.get $a) (i32.const 16)))))
   (i32.load (i32.const 300)))
 (func (export "poke") (param $a i32) (result i32)
   (i32.store8 (local.get $a) (i32.const 9))
   (i32.add (i32.load8_u (local.get $a)) (i32.load8_u (i32.const 20)))))
"""


def readonly_case(db):
    from wasm2sql.compiler import Options
    import tempfile
    data = harness.wat2wasm(RO_WAT)
    nat = Native(data)
    with tempfile.NamedTemporaryFile(suffix=".wasm", delete=False) as f:
        f.write(data)
    try:
        m = api.load(f.name)
        got = []
        want = []
        for export, arg in (("go", 0), ("go", 4), ("go", 9), ("poke", 100), ("poke", 4000)):
            c = api.compile_module(m, export, db.name, Options(rodata=True))
            cols, rows = db.query(build(c, args=[arg], out="int"))
            got.append(int(rows[0][0]) & 0xFFFFFFFF)
            want.append(nat.call(export, [arg])[1][0] & 0xFFFFFFFF)
        c = api.compile_module(m, "poke", db.name, Options(rodata=True))
        try:
            db.query(build(c, args=[18], out="int"))
            got.append("no trap")
        except Exception as e:
            got.append("trap" if "write to read-only data" in str(e) else str(e)[:100])
        want.append("trap")
        return got == want or (got, want)
    finally:
        os.unlink(f.name)


def native_sjlj(path, data):
    sys.path.insert(0, os.path.join(ROOT, "examples", "wow", "python"))
    import native
    return native.run_deep(path, data)[0]


STDIN_TEXTS = [b"", b"Hello, Database!\n", bytes(range(32, 127)) * 40]


def cases(dbname="sqlite"):
    out = []
    for t in TEXTS:
        out.append(("sha256 %d bytes" % len(t), lambda db, t=t: run_buffer(db, wasm_path("sha256.wasm"), "sha256_hex", t, "text"),
                    hashlib.sha256(t).hexdigest().encode()))
    for t in TEXTS[:4]:
        out.append(("base64 encode %d bytes" % len(t), lambda db, t=t: run_buffer(db, wasm_path("base64.wasm"), "b64encode", t),
                    base64.b64encode(t)))
    out.append(("base64 decode", lambda db: run_buffer(db, wasm_path("base64.wasm"), "b64decode", base64.b64encode(TEXTS[3])), TEXTS[3]))
    for t in TEXTS:
        out.append(("crc32 %d bytes" % len(t), lambda db, t=t: run_int(db, wasm_path("crc32.wasm"), "crc32", t), zlib.crc32(t)))
    out.append(("C printf via WASI", lambda db: run_stdout(db, wasm_path("hello.wasm"), "_start"),
                native_stdout(wasm_path("hello.wasm"), "_start")))
    out.append(("Lisp interpreter", lambda db: run_buffer(db, wasm_path("lisp.wasm"), "run", LISP_SMALL, "stdout"),
                native_stdout(wasm_path("lisp.wasm"), "run", LISP_SMALL)))
    blobs = [gzip.compress(TEXTS[2]), gzip.compress(TEXTS[4], 9), gzip.compress(" ".join(str(i * i) for i in range(300)).encode())]
    out.append(("gunzip blobs stored in a table", lambda db: [x.encode("latin-1") if isinstance(x, str) else x for x in gunzip_table(db, blobs)],
                [gzip.decompress(b) for b in blobs]))
    rot = wasm_path("rot13.wasm")
    for t in STDIN_TEXTS if dbname != "duckdb" else STDIN_TEXTS[:2]:
        out.append(("stdin via fd_read, %d bytes" % len(t), lambda db, t=t: run_stdin(db, rot, t), native_stdin(rot, t)))
    out.append(("read-only data mode", readonly_case, True))
    out.append(("setjmp/longjmp error recovery", lambda db: run_stdin(db, wasm_path("longjmp.wasm"), CALC),
                native_sjlj(wasm_path("longjmp.wasm"), CALC)))
    if dbname != "duckdb":
        out.append(("setjmp/longjmp, streamed", lambda db: run_stdin(db, wasm_path("longjmp.wasm"), CALC, True),
                    native_sjlj(wasm_path("longjmp.wasm"), CALC)))
        t = STDIN_TEXTS[2]
        out.append(("stdin, streamed stdout", lambda db, t=t: run_stdin(db, rot, t, True), native_stdin(rot, t)))
        out.append(("streamed printf chunks", lambda db: run_stream_chunks(db, wasm_path("hello.wasm")),
                    native_stdout(wasm_path("hello.wasm"), "_start")))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="sqlite,postgres,duckdb")
    ap.add_argument("--only", default=None)
    args = ap.parse_args()
    results = {}
    for dbname in args.db.split(","):
        db = connect(dbname)
        ok = fail = 0
        for name, fn, expect in cases(dbname):
            if args.only and args.only not in name:
                continue
            t = time.time()
            try:
                got = fn(db)
            except Exception as e:
                got = "error: %s" % str(e)[:300]
            if isinstance(expect, list) and isinstance(got, list):
                good = all(e is None or g == e for g, e in zip(got, expect)) and len(got) == len(expect)
            else:
                good = got == expect
            if good:
                ok += 1
                print("ok   %-8s %-34s %.2fs" % (dbname, name, time.time() - t), flush=True)
            else:
                fail += 1
                print("FAIL %-8s %-34s got %r expected %r" % (dbname, name, str(got)[:200], str(expect)[:200]), flush=True)
        results[dbname] = (ok, fail)
        db.close()
    print()
    for dbname, (ok, fail) in results.items():
        print("%-10s %d passed, %d failed" % (dbname, ok, fail))
    return 1 if any(f for _, f in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
