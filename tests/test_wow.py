import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "examples", "wow"))

import wow

PYDIR = os.path.join(ROOT, "examples", "wow", "python")
sys.path.insert(0, PYDIR)
LONG = {"mandelbrot.py"}

TEXTS = ["https://github.com/zaydmulani09/wasm2sql", "HELLO SQL", "Ünïcødé and emoji \U0001F600 inside a QR code"]


def check_qr(db, text):
    data = text.encode()
    r = wow.run(wow.wasm("qr.wasm"), "run", db, data)
    if r.output != wow.native(wow.wasm("qr.wasm"), "run", data):
        return "output differs from wasmtime"
    lines = r.output.decode().rstrip("\n").split("\n")
    if r.out_rows != len(lines):
        return "expected one row per line, got %d rows for %d lines" % (r.out_rows, len(lines))
    got = wow.decode_qr(wow.grid_png(wow.qr_grid(r.output.decode()), os.path.join(wow.OUT, "test_qr.png")))
    if got != [text]:
        return "decoded %r" % got
    return None


def check_raytrace(db):
    path = wow.wasm("raytrace_small.wasm")
    r = wow.run(path, "_start", db)
    if r.output != wow.native(path, "_start"):
        return "image differs from wasmtime"
    img = wow.ppm_image(r.output)
    if img.size != (64, 36):
        return "image size %r" % (img.size,)
    if r.out_rows != 37:
        return "expected a header row and 36 scanline rows, got %d" % r.out_rows
    raw = img.tobytes()
    colors = len(set(raw[i:i + 3] for i in range(0, len(raw), 3)))
    if colors < 200:
        return "only %d colors" % colors
    return None


def check_video(db):
    with open(os.path.join(wow.HERE, "clip3.m1v"), "rb") as f:
        data = f.read()
    w, h = wow.m1v_size(data)
    r = wow.run(wow.wasm("mpeg.wasm"), "_start", db, stdin=data)
    if r.output != wow.native(wow.wasm("mpeg.wasm"), "_start", stdin=data):
        return "frames differ from wasmtime"
    frames = wow.frames_from(r.output, w, h)
    if len(frames) != 3 or len(r.output) != 3 * w * h * 3:
        return "got %d frames" % len(frames)
    if r.out_rows != 3 * h // 2:
        return "expected one row per pair of scanlines, got %d" % r.out_rows
    return None


def check_python(db, name):
    import pyql
    with open(os.path.join(PYDIR, "programs", name), "rb") as f:
        src = f.read()
    r = pyql.run(src, db)
    same, cp = pyql.check(src, r.output)
    if not same:
        return "output differs from wasmtime: %r" % r.output[:200]
    if not cp:
        return "output differs from CPython: %r" % r.output[:200]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="sqlite,postgres")
    ap.add_argument("--video-db", default="sqlite")
    ap.add_argument("--python-db", default="sqlite")
    args = ap.parse_args()
    os.makedirs(wow.OUT, exist_ok=True)
    cases = []
    for db in args.db.split(","):
        for t in TEXTS:
            cases.append(("qr %r" % t[:24], db, lambda db=db, t=t: check_qr(db, t)))
        cases.append(("raytrace 64x36", db, lambda db=db: check_raytrace(db)))
    for db in args.video_db.split(","):
        if db:
            cases.append(("mpeg-1 decode, 3 frames", db, lambda db=db: check_video(db)))
    skip_long = os.environ.get("WASM2SQL_SKIP_LONG", "") not in ("", "0")
    for db in args.python_db.split(","):
        if not db:
            continue
        for name in sorted(os.listdir(os.path.join(PYDIR, "programs"))):
            if name.endswith(".py") and not (skip_long and name in LONG):
                cases.append(("python " + name, db, lambda db=db, name=name: check_python(db, name)))
    fails = 0
    for name, db, fn in cases:
        t = time.time()
        try:
            err = fn()
        except Exception as e:
            err = "error: %s" % str(e)[:300]
        if err:
            fails += 1
            print("FAIL %-8s %-34s %s" % (db, name, err), flush=True)
        else:
            print("ok   %-8s %-34s %.2fs" % (db, name, time.time() - t), flush=True)
    print("\n%d passed, %d failed" % (len(cases) - fails, fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
