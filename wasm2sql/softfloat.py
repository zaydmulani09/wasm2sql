import os

from . import wasm

DIRECT = {
    "f64.add": "__adddf3", "f64.sub": "__subdf3", "f64.mul": "__muldf3", "f64.div": "__divdf3",
    "f32.add": "__addsf3", "f32.sub": "__subsf3", "f32.mul": "__mulsf3", "f32.div": "__divsf3",
    "f64.promote_f32": "__extendsfdf2", "f32.demote_f64": "__truncdfsf2",
}

BITS = {"abs", "neg", "copysign", "const", "load", "store", "reinterpret_i32", "reinterpret_i64",
        "reinterpret_f32", "reinterpret_f64"}

_cache = {}


def target(op):
    if op in DIRECT:
        return DIRECT[op]
    ty, name = op.split(".", 1)
    if ty in ("f32", "f64"):
        if name in BITS or name.startswith("load") or name.startswith("store"):
            return None
        return "w2s_%s_%s" % (ty, name)
    if "_f32" in name or "_f64" in name:
        if name.startswith("reinterpret"):
            return None
        return "w2s_%s_%s" % (ty, name)
    return None


def library():
    if "lib" not in _cache:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "softfloat.wasm")
        with open(path, "rb") as f:
            _cache["lib"] = wasm.parse(f.read())
    return _cache["lib"]


def attach(module):
    if getattr(module, "softfloat_attached", False):
        return module
    module.softfloat_attached = True
    needed = set()
    for f in module.funcs:
        if f.body is None:
            continue
        for ins in f.body:
            if len(ins) == 1 and "." in ins[0] and target(ins[0]):
                needed.add(ins[0])
    if not needed:
        return module
    lib = library()
    base = len(module.funcs)
    tbase = len(module.types)
    module.types.extend(lib.types)
    for f in lib.funcs:
        g = wasm.Func(base + f.index, tbase + f.typeidx, f.params, f.results)
        g.locals = f.locals
        g.body = [("call", ins[1] + base) if ins[0] == "call" else ins for ins in f.body]
        g.name = f.name
        module.funcs.append(g)
    index = {name: base + idx for name, (kind, idx) in lib.exports.items() if kind == "func"}
    for f in module.funcs[:base]:
        if f.body is None:
            continue
        f.body = [("call", index[target(ins[0])]) if len(ins) == 1 and "." in ins[0] and ins[0] in needed else ins
                  for ins in f.body]
    return module
