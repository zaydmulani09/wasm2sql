import json
import struct
import time

from wasm2sql import api, wasm
from wasm2sql.assemble import build
from wasm2sql.compiler import Options


def inspect(data):
    m = wasm.parse(bytes(data))
    funcs = []
    globs = []
    for name, (kind, idx) in m.exports.items():
        if kind == "func":
            f = m.funcs[idx]
            funcs.append({"name": name, "params": list(f.params), "results": list(f.results)})
        elif kind == "global":
            g = m.globals[idx]
            if isinstance(g.get("init"), int):
                globs.append({"name": name, "value": g["init"]})
    imports = ["%s.%s" % f.import_ for f in m.funcs if f.import_ is not None]
    return json.dumps({"funcs": funcs, "globals": globs, "imports": imports})


def arg_value(t, s):
    s = str(s).strip()
    if t == "f32":
        return struct.unpack("<i", struct.pack("<f", float(s)))[0]
    if t == "f64":
        return struct.unpack("<q", struct.pack("<d", float(s)))[0]
    return int(s, 0)


def compile_sql(data, export, args, buffer, input_data, output, bounds):
    t0 = time.perf_counter()
    m = wasm.parse(bytes(data))
    c = api.compile_module(m, export, "sqlite", Options(bounds=bool(bounds)))
    buf = api.resolve_buffer(m, buffer) if buffer else None
    params = list(c.target.params)
    results = list(c.target.results)
    if buf is not None:
        inp = bytes(input_data or b"")
        sql = build(c, input_sql=c.d.blob_lit(inp), input_kind="blob", buf=buf, out=output, raw=True)
        vals = []
    else:
        vals = [arg_value(t, v) for t, v in zip(params, args)]
        if len(vals) != len(params):
            raise ValueError("%s takes %d arguments, got %d" % (export, len(params), len(vals)))
        sql = build(c, args=vals, out=output, raw=True)
    sql += ";\n"
    return json.dumps({
        "sql": sql,
        "seconds": time.perf_counter() - t0,
        "states": len(c.segs),
        "registers": c.nregs,
        "warnings": list(c.warnings),
        "buffer": buf,
        "params": params,
        "results": results,
        "args": [str(v) for v in vals],
        "usesStdout": bool(c.uses_out),
    })
