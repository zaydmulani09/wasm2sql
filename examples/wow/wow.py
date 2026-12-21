import argparse
import io
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from wasm2sql import api
from wasm2sql.compiler import Options
from wasm2sql.assemble import build
from wasm2sql.runner import connect

QR_TEXT = "https://github.com/zaydmulani09/wasm2sql"
OUT = os.path.join(HERE, "out")


def wasm(name):
    return os.path.join(HERE, name)


def chunk_sql(path, export, db, data=None, stdin=None, rodata=False):
    m = api.load(path)
    c = api.compile_module(m, export, db, Options(stream=True, rodata=rodata))
    if data is None:
        return build(c, out="chunks", stdin=stdin)
    buf = api.resolve_buffer(m, "BUF")
    return build(c, input_sql=c.d.blob_lit(data), buf=buf, out="chunks")


class Run:
    def __init__(self, db, rows, seconds, sql_bytes):
        self.db = db
        self.rows = rows
        self.seconds = seconds
        self.sql_bytes = sql_bytes
        self.output = b"".join(bytes(r[1]) for r in rows if r[1] is not None)
        self.steps = max(int(r[0]) for r in rows)
        self.out_rows = sum(1 for r in rows if r[1] is not None and len(r[1]) > 0)


def run(path, export, dbname, data=None, on_row=None, stdin=None, rodata=False):
    sql = chunk_sql(path, export, dbname, data, stdin, rodata)
    db = connect(dbname)
    t = time.perf_counter()
    rows = []
    if dbname == "sqlite":
        cur = db.conn.execute(sql)
        for r in cur:
            rows.append(r)
            if on_row:
                on_row(r, time.perf_counter() - t)
    else:
        cols, rows = db.query(sql)
        rows = sorted(rows, key=lambda r: int(r[0]))
    el = time.perf_counter() - t
    db.close()
    if not any(r[2] for r in rows):
        raise RuntimeError("the program did not finish")
    return Run(dbname, sorted(rows, key=lambda r: int(r[0])), el, len(sql))


def native(path, export, data=None, stdin=None):
    import wasmtime as wt
    engine = wt.Engine()
    module = wt.Module.from_file(engine, path)
    store = wt.Store(engine)
    linker = wt.Linker(engine)
    linker.define_wasi()
    cfg = wt.WasiConfig()
    fd, name = tempfile.mkstemp()
    os.close(fd)
    cfg.stdout_file = name
    if stdin is not None:
        fd, iname = tempfile.mkstemp()
        os.write(fd, stdin)
        os.close(fd)
        cfg.stdin_file = iname
    store.set_wasi(cfg)
    inst = linker.instantiate(store, module)
    ex = inst.exports(store)
    try:
        if data is None:
            ex[export](store)
        else:
            ex["memory"].write(store, data, ex["BUF"].value(store))
            ex[export](store, len(data))
    except wt.ExitTrap as e:
        if e.code != 0:
            raise
    with open(name, "rb") as f:
        out = f.read()
    os.unlink(name)
    if stdin is not None:
        os.unlink(iname)
    return out


def qr_grid(text):
    lines = text.rstrip("\n").split("\n")
    grid = []
    for line in lines:
        top, bottom = [], []
        for ch in line:
            top.append(ch in "\u2588\u2580")
            bottom.append(ch in "\u2588\u2584")
        grid.append(top)
        grid.append(bottom)
    return grid


def grid_png(grid, path=None, scale=12, border=2):
    from PIL import Image
    h = len(grid)
    w = len(grid[0])
    img = Image.new("L", ((w + 2 * border) * scale, (h + 2 * border) * scale), 255)
    px = img.load()
    for y in range(h):
        for x in range(w):
            if not grid[y][x]:
                for dy in range(scale):
                    for dx in range(scale):
                        px[(x + border) * scale + dx, (y + border) * scale + dy] = 0
    if path:
        img.save(path)
    return img


def decode_qr(img):
    import zxingcpp
    res = zxingcpp.read_barcodes(img)
    return [r.text for r in res]


def ppm_image(data):
    from PIL import Image
    return Image.open(io.BytesIO(data))


def frames_from(data, w, h):
    size = w * h * 3
    return [data[i:i + size] for i in range(0, len(data) - size + 1, size)]


def clip_size(path):
    import subprocess
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", path], capture_output=True, text=True, check=True)
    w, h = p.stdout.strip().split(",")
    return int(w), int(h)


def m1v_size(data):
    i = data.index(b"\x00\x00\x01\xb3")
    w = (data[i + 4] << 4) | (data[i + 5] >> 4)
    h = ((data[i + 5] & 15) << 8) | data[i + 6]
    return w, h


def record(name, r, **extra):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "results.json")
    data = {}
    if os.path.exists(path):
        with open(path) as f:
            data = json.load(f)
    item = {"steps": r.steps, "rows": r.out_rows, "seconds": round(r.seconds, 2), "sql_bytes": r.sql_bytes}
    item.update(extra)
    data["%s/%s" % (name, r.db)] = item
    with open(path, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)


def report(name, r, extra=""):
    print("%-9s %-8s steps %9d  rows %6d  %8.2f s  %7.0f steps/s  SQL %5d KB%s" % (
        name, r.db, r.steps, r.out_rows, r.seconds, r.steps / max(r.seconds, 1e-9), r.sql_bytes // 1024, extra))


def do_qr(dbs, text, save=True):
    data = text.encode()
    nat = native(wasm("qr.wasm"), "run", data)
    results = []
    for db in dbs:
        r = run(wasm("qr.wasm"), "run", db, data)
        assert r.output == nat, "QR output differs from wasmtime in %s" % db
        grid = qr_grid(r.output.decode())
        os.makedirs(OUT, exist_ok=True)
        img = grid_png(grid, os.path.join(OUT, "qr.png"))
        got = decode_qr(img)
        assert got == [text], "decoded %r" % got
        report("qr", r, "  decoded %r" % got[0])
        record("qr", r, text=text, modules=len(grid[0]) - 4)
        results.append(r)
    return results


def do_raytrace(dbs, name="raytrace.wasm"):
    nat = native(wasm(name), "_start")
    results = []
    for db in dbs:
        r = run(wasm(name), "_start", db)
        assert r.output == nat, "image differs from wasmtime in %s" % db
        img = ppm_image(r.output)
        os.makedirs(OUT, exist_ok=True)
        img.save(os.path.join(OUT, name.replace(".wasm", ".png")))
        report("raytrace", r, "  %dx%d, identical to wasmtime" % img.size)
        record(name.replace(".wasm", ""), r, width=img.size[0], height=img.size[1])
        results.append(r)
    return results


def do_video(dbs, clip="clip.m1v", name="mpeg.wasm"):
    with open(os.path.join(HERE, clip), "rb") as f:
        data = f.read()
    w, h = m1v_size(data)
    nat = native(wasm(name), "_start", stdin=data)
    results = []
    for db in dbs:
        r = run(wasm(name), "_start", db, stdin=data)
        assert r.output == nat, "frames differ from wasmtime in %s" % db
        frames = frames_from(r.output, w, h)
        os.makedirs(OUT, exist_ok=True)
        with open(os.path.join(OUT, clip.replace(".m1v", ".rgb")), "wb") as f:
            f.write(r.output)
        record(clip.replace(".m1v", ""), r, frames=len(frames), width=w, height=h,
               seconds_per_frame=round(r.seconds / max(len(frames), 1), 2))
        report("video", r, "  %d frames %dx%d, %.2f s per frame, identical to wasmtime" % (
            len(frames), w, h, r.seconds / max(len(frames), 1)))
        results.append(r)
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["qr", "raytrace", "video", "all"])
    ap.add_argument("--db", default="sqlite")
    ap.add_argument("--text", default=QR_TEXT)
    ap.add_argument("--clip", default="clip.m1v")
    ap.add_argument("--wasm", default=None)
    args = ap.parse_args()
    dbs = args.db.split(",")
    if args.what in ("qr", "all"):
        do_qr(dbs, args.text)
    if args.what in ("raytrace", "all"):
        do_raytrace(dbs, args.wasm or "raytrace.wasm")
    if args.what in ("video", "all"):
        do_video(dbs, args.clip, args.wasm or "mpeg.wasm")


if __name__ == "__main__":
    main()
