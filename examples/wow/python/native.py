import os
import sys
import tempfile

import wasmtime as wt


class LongJump(Exception):
    pass


def sig_types(name):
    s = name[len("invoke_"):]
    t = wt.ValType.i32()
    res = [] if s[0] == "v" else [t]
    return [t] * len(s), res


def run(path, stdin=b""):
    cfg0 = wt.Config()
    cfg0.max_wasm_stack = 2 * 1024 * 1024
    engine = wt.Engine(cfg0)
    module = wt.Module.from_file(engine, path)
    store = wt.Store(engine)
    linker = wt.Linker(engine)
    linker.define_wasi()
    cfg = wt.WasiConfig()
    fd, oname = tempfile.mkstemp()
    os.close(fd)
    fd, iname = tempfile.mkstemp()
    os.write(fd, stdin)
    os.close(fd)
    cfg.stdout_file = oname
    cfg.stdin_file = iname
    store.set_wasi(cfg)
    box = {}

    def make_invoke(void):
        def inv(caller, idx, *args):
            r = invoke(caller, idx, *args)
            return None if void else r
        return inv

    def invoke(caller, idx, *args):
        ex = box["ex"]
        sp = ex["__stack_pointer"].value(caller)
        f = ex["__indirect_function_table"].get(caller, idx)
        try:
            return f(caller, *args)
        except LongJump:
            ex["__stack_pointer"].set_value(caller, sp)
            ex["setThrew"](caller, 1, 0)
            return 0

    def longjmp(caller, env, val):
        box["ex"]["setThrew"](caller, env, val or 1)
        raise LongJump()

    for imp in module.imports:
        if imp.module == "env" and imp.name.startswith("invoke_"):
            p, r = sig_types(imp.name)
            linker.define_func("env", imp.name, wt.FuncType(p, r), make_invoke(not r), access_caller=True)
    i32 = wt.ValType.i32()
    linker.define_func("env", "emscripten_longjmp", wt.FuncType([i32, i32], []), longjmp, access_caller=True)
    inst = linker.instantiate(store, module)
    box["ex"] = inst.exports(store)
    code = 0
    try:
        box["ex"]["_start"](store)
    except wt.ExitTrap as e:
        code = e.code
    with open(oname, "rb") as f:
        out = f.read()
    os.unlink(oname)
    os.unlink(iname)
    return out, code


def run_deep(path, stdin=b""):
    import threading
    box = {}

    def go():
        try:
            box["r"] = run(path, stdin)
        except BaseException as e:
            box["e"] = e

    old = threading.stack_size()
    threading.stack_size(512 * 1024 * 1024)
    lim = sys.getrecursionlimit()
    sys.setrecursionlimit(1000000)
    try:
        t = threading.Thread(target=go)
        t.start()
        t.join()
    finally:
        threading.stack_size(old)
        sys.setrecursionlimit(lim)
    if "e" in box:
        raise box["e"]
    return box["r"]


if __name__ == "__main__":
    src = open(sys.argv[2], "rb").read() if len(sys.argv) > 2 else sys.stdin.buffer.read()
    out, code = run_deep(sys.argv[1], src)
    sys.stdout.buffer.write(out)
    sys.exit(code)
