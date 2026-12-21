import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import wow
import native

WASM = os.path.join(HERE, "python.wasm")
PROGRAMS = os.path.join(HERE, "programs")


def cpython(src):
    p = subprocess.run([sys.executable, "-I", "-c", src.decode()], capture_output=True)
    return p.stdout


def run(src, db, live=False):
    def on_row(r, t):
        if r[1]:
            sys.stdout.write(bytes(r[1]).decode(errors="replace"))
            sys.stdout.flush()
    return wow.run(WASM, "_start", db, stdin=src, on_row=on_row if live else None, rodata=True)


def check(src, out):
    nat, code = native.run_deep(WASM, src)
    return out == nat, out == cpython(src)


def show(path, speed):
    with open(path, "rb") as f:
        src = f.read()
    name = os.path.basename(path)
    print("\033[1;36m%s\033[0m" % name)
    for line in src.decode().splitlines():
        print("\033[2m  %s\033[0m" % line)
    t = time.perf_counter()
    sql = wow.chunk_sql(WASM, "_start", "sqlite", None, src, rodata=True)
    print("\033[1;36mcompiled to one SQL query: %.1f MB, %.1f s; output rows stream in below\033[0m%s" % (
        len(sql) / 1e6, time.perf_counter() - t,
        "   \033[33m[recording sped up %sx here, times shown are real]\033[0m" % speed if speed != "1" else ""))
    sys.stdout.write("\033]2;w2s-speed %s\007" % speed)
    sql = sql.replace("FROM s WHERE length(o) > 0 OR", "FROM s WHERE length(o) > 0 OR n % 4000 = 0 OR")
    import sqlite3
    db = sqlite3.connect(":memory:")
    t0 = time.perf_counter()
    out = []
    steps = 0
    status = ""
    pend = b""
    for step, chunk, done in db.execute(sql):
        steps = int(step)
        el = time.perf_counter() - t0
        if chunk:
            out.append(bytes(chunk))
            pend += bytes(chunk)
            if b"\n" in pend:
                full, pend = pend.rsplit(b"\n", 1)
                sys.stdout.write("\r\033[K" + full.decode(errors="replace") + "\n")
        status = "\033[2mstep %s, %.1f s\033[0m" % (format(steps, ","), el)
        sys.stdout.write("\r\033[K" + status)
        sys.stdout.flush()
    el = time.perf_counter() - t0
    sys.stdout.write("\033]2;w2s-speed 1\007\r\033[K" + (pend.decode(errors="replace") + "\n" if pend else ""))
    output = b"".join(out)
    same, cp = check(src, output)
    print("\033[1;32m%s steps in %.1f s inside SQLite. wasmtime: %s. CPython: %s.\033[0m" % (
        format(steps, ","), el, "identical" if same else "DIFFERENT", "identical" if cp else "DIFFERENT"))
    return 0 if same and cp else 1


def program_files(names):
    if names:
        return names
    return [os.path.join(PROGRAMS, f) for f in sorted(os.listdir(PROGRAMS)) if f.endswith(".py")]


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("file")
    r.add_argument("--db", default="sqlite")
    r.add_argument("--check", action="store_true")
    b = sub.add_parser("bench")
    b.add_argument("files", nargs="*")
    b.add_argument("--db", default="sqlite")
    b.add_argument("--json", default=None)
    sh = sub.add_parser("show")
    sh.add_argument("file")
    sh.add_argument("--speed", default=os.environ.get("W2S_SPEED", "1"))
    args = ap.parse_args()
    if args.cmd == "show":
        return show(args.file, args.speed)
    if args.cmd == "run":
        with open(args.file, "rb") as f:
            src = f.read()
        res = run(src, args.db, live=args.db == "sqlite")
        if args.db != "sqlite":
            sys.stdout.write(res.output.decode(errors="replace"))
        line = "%s: %d steps in %.1f s, %d rows of output, %.1f MB of SQL" % (
            args.db, res.steps, res.seconds, res.out_rows, res.sql_bytes / 1e6)
        if args.check:
            same, cp = check(src, res.output)
            line += "; wasmtime: %s; CPython: %s" % ("identical" if same else "DIFFERENT", "identical" if cp else "DIFFERENT")
        print(line, file=sys.stderr)
        return 0
    rows = []
    for path in program_files(args.files):
        with open(path, "rb") as f:
            src = f.read()
        res = run(src, args.db)
        same, cp = check(src, res.output)
        rows.append((os.path.basename(path), args.db, res.steps, res.seconds, same, cp))
        print("| %s | %s | %s | %.1f s | %s | %s |" % (
            rows[-1][0], args.db, format(res.steps, ","), res.seconds, "yes" if same else "NO", "yes" if cp else "NO"), flush=True)
    if args.json:
        import json
        with open(args.json, "w") as f:
            json.dump([{"program": r[0], "db": r[1], "steps": r[2], "seconds": round(r[3], 2), "wasmtime": r[4],
                        "cpython": r[5]} for r in rows], f, indent=1)
    return 0 if all(r[4] and r[5] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
