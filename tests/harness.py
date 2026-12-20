import os
import random
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from wasm2sql import wasm, api
from wasm2sql.assemble import build
from wasm2sql.runner import connect, DBError

SPECIAL32 = [0, 1, 2, 3, 7, 31, 32, 33, 63, 64, 255, 256, 0x7F, 0x80, 0xFF, 0x7FFF, 0x8000, 0xFFFF, 0x10000,
             0x7FFFFFFF, 0x80000000, 0x80000001, 0xFFFFFFFE, 0xFFFFFFFF, 0x12345678, 0xDEADBEEF]
SPECIAL64 = [0, 1, 2, 3, 31, 32, 33, 63, 64, 65, 0xFF, 0xFFFFFFFF, 0x100000000, 0x7FFFFFFF, 0x80000000,
             (1 << 63) - 1, -(1 << 63), -(1 << 63) + 1, -1, -2, -0x80000000, 0x123456789ABCDEF0,
             -0x123456789ABCDEF, 0xFEDCBA987654321]


def wat2wasm(text):
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "m.wat")
        out = os.path.join(td, "m.wasm")
        with open(src, "w") as f:
            f.write(text)
        p = subprocess.run(["wat2wasm", "--enable-all", src, "-o", out], capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError(p.stderr)
        with open(out, "rb") as f:
            return f.read()


FSPECIAL32 = [0, 0x80000000, 0x3F800000, 0xBF800000, 0x7F800000, 0xFF800000, 0x7FC00000, 0x00000001, 0x007FFFFF,
              0x3F000000, 0x3FC00000, 0x40200000, 0x4F000000, 0xCF000000, 0x4F800000, 0x5F000000, 0xDF000000,
              0x3EFFFFFF, 0x4B000001, 0x7F7FFFFF]
FSPECIAL64 = [0, 1 << 63, 0x3FF0000000000000, 0xBFF0000000000000, 0x7FF0000000000000, 0xFFF0000000000000,
              0x7FF8000000000000, 1, 0x000FFFFFFFFFFFFF, 0x3FE0000000000000, 0x3FF8000000000000, 0x4004000000000000,
              0x41E0000000000000, 0xC1E0000000000000, 0x41F0000000000000, 0x43E0000000000000, 0xC3E0000000000000,
              0x43F0000000000000, 0x3FDFFFFFFFFFFFFF, 0x4330000000000001, 0x7FEFFFFFFFFFFFFF, 0xC1E0000000200000]


def rand_float(t, rng):
    if t == "f32":
        if rng.random() < 0.35:
            v = rng.choice(FSPECIAL32)
        elif rng.random() < 0.5:
            v = struct.unpack("<I", struct.pack("<f", rng.uniform(-1e6, 1e6) * rng.choice([1, 1e-3, 1e3])))[0]
        else:
            v = rng.getrandbits(32)
        return v - (1 << 32) if v >> 31 else v
    if rng.random() < 0.35:
        v = rng.choice(FSPECIAL64)
    elif rng.random() < 0.5:
        v = struct.unpack("<Q", struct.pack("<d", rng.uniform(-1e9, 1e9) * rng.choice([1, 1e-6, 1e6, 1e15])))[0]
    else:
        v = rng.getrandbits(64)
    return v - (1 << 64) if v >> 63 else v


def to_native(t, v):
    if t == "f32":
        return struct.unpack("<f", struct.pack("<I", v & 0xFFFFFFFF))[0]
    if t == "f64":
        return struct.unpack("<d", struct.pack("<Q", v & ((1 << 64) - 1)))[0]
    return v


def rand_val(t, rng):
    if t in ("f32", "f64"):
        return rand_float(t, rng)
    if t in ("i32", "f32"):
        if rng.random() < 0.4:
            v = rng.choice(SPECIAL32)
        elif rng.random() < 0.5:
            v = rng.getrandbits(rng.choice([4, 8, 16, 32]))
        else:
            v = rng.getrandbits(32)
        return v - (1 << 32) if v >> 31 else v
    if rng.random() < 0.4:
        v = rng.choice(SPECIAL64)
    else:
        v = rng.getrandbits(rng.choice([8, 32, 48, 64]))
        v &= (1 << 64) - 1
        if v >> 63:
            v -= 1 << 64
    return v


class Native:
    def __init__(self, data):
        import wasmtime
        self.wt = wasmtime
        self.engine = wasmtime.Engine()
        self.module = wasmtime.Module(self.engine, data)

    def call(self, export, args, fuel=None):
        wt = self.wt
        store = wt.Store(self.engine)
        linker = wt.Linker(self.engine)
        linker.define_wasi()
        cfg = wt.WasiConfig()
        out = tempfile.NamedTemporaryFile(delete=False)
        out.close()
        cfg.stdout_file = out.name
        store.set_wasi(cfg)
        inst = linker.instantiate(store, self.module)
        f = inst.exports(store)[export]
        code = None
        try:
            r = f(store, *args)
            status = "ok"
        except wt.ExitTrap as e:
            r = None
            status = "ok"
            code = e.code
        except wt.Trap as e:
            r = None
            status = "trap"
        except wt.WasmtimeError as e:
            if "exit" in str(e):
                r = None
                status = "ok"
            else:
                r = None
                status = "trap"
        with open(out.name, "rb") as fh:
            stdout = fh.read()
        os.unlink(out.name)
        if r is None:
            res = ()
        elif isinstance(r, list):
            res = tuple(r)
        else:
            res = (r,)
        return status, res, stdout, code, inst, store


def norm(t, v):
    if v is None:
        return None
    if t == "f32":
        if isinstance(v, float):
            v = struct.unpack("<I", struct.pack("<f", v))[0]
        v &= 0xFFFFFFFF
        return ("f32", v) if not is_nan32(v) else ("f32", "nan")
    if t == "f64":
        if isinstance(v, float):
            v = struct.unpack("<Q", struct.pack("<d", v))[0]
        v &= (1 << 64) - 1
        return ("f64", v) if not is_nan64(v) else ("f64", "nan")
    v = int(v)
    if t == "i32":
        v &= 0xFFFFFFFF
        return v - (1 << 32) if v >> 31 else v
    v &= (1 << 64) - 1
    return v - (1 << 64) if v >> 63 else v


def is_nan32(v):
    return (v >> 23) & 0xFF == 0xFF and v & 0x7FFFFF


def is_nan64(v):
    return (v >> 52) & 0x7FF == 0x7FF and v & ((1 << 52) - 1)


class DBRunner:
    def __init__(self, dbs):
        self.dbs = {}
        for name in dbs:
            self.dbs[name] = connect(name)

    def run_batch(self, c, rows, max_steps=None):
        db = self.dbs[c.dname]
        sql = build(c, raw=True, batch=rows, max_steps=max_steps)
        try:
            cols, res = db.query(sql)
            out = []
            for r in res:
                out.append(("ok", tuple(r[1:1 + len(c.target.results)]), r[-2]))
            if len(out) != len(rows):
                raise DBError("row count mismatch %d != %d" % (len(out), len(rows)))
            return out
        except DBError as e:
            if len(rows) == 1:
                msg = str(e)
                return [("trap" if "wasm trap" in msg else "error", msg, 0)]
            out = []
            for r in rows:
                out += self.run_batch(c, [r], max_steps)
            return out


def compare_export(data, module, export, dbs, runner, ninputs=40, seed=1, fixed=None, max_steps=None):
    rng = random.Random(seed)
    nat = Native(data)
    params, results = module.types[module.funcs[module.exports[export][1]].typeidx]
    inputs = list(fixed or [])
    while len(inputs) < ninputs:
        inputs.append([rand_val(t, rng) for t in params])
    expect = []
    for a in inputs:
        st, r, _, _, _, _ = nat.call(export, [to_native(t, v) for t, v in zip(params, a)])
        expect.append((st, tuple(norm(t, v) for t, v in zip(results, r)) if st == "ok" else None))
    report = {}
    for db in dbs:
        c = api.compile_module(module, export, db)
        got = runner.run_batch(c, inputs, max_steps)
        fails = []
        for a, e, g in zip(inputs, expect, got):
            if g[0] == "error":
                fails.append((a, e, g[1]))
                continue
            gv = (g[0], tuple(norm(t, v) for t, v in zip(results, g[1])) if g[0] == "ok" else None)
            if gv != e:
                fails.append((a, e, gv))
        report[db] = (len(inputs), fails)
    return report
