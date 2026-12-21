E = ("empty",)


def ret(v):
    return [("i32.const", v), ("end",)]


def store_zero_and_ret(ptrs, v=0):
    body = []
    for p in ptrs:
        body += [("local.get", p), ("i32.const", 0), ("i32.store", 0)]
    return body + ret(v)


FD_WRITE = [
    ("block", E),
    ("loop", E),
    ("local.get", 2), ("i32.eqz",), ("br_if", 1),
    ("local.get", 1), ("i32.load", 0), ("local.get", 1), ("i32.load", 4), ("@out",),
    ("local.get", 4), ("local.get", 1), ("i32.load", 4), ("i32.add",), ("local.set", 4),
    ("local.get", 1), ("i32.const", 8), ("i32.add",), ("local.set", 1),
    ("local.get", 2), ("i32.const", 1), ("i32.sub",), ("local.set", 2),
    ("br", 0),
    ("end",),
    ("end",),
    ("local.get", 3), ("local.get", 4), ("i32.store", 0),
    ("i32.const", 0),
    ("end",),
]

FD_READ = [
    ("block", E),
    ("loop", E),
    ("local.get", 2), ("i32.eqz",), ("br_if", 1),
    ("local.get", 1), ("i32.load", 0), ("local.get", 1), ("i32.load", 4), ("@in",), ("local.set", 5),
    ("local.get", 4), ("local.get", 5), ("i32.add",), ("local.set", 4),
    ("local.get", 5), ("local.get", 1), ("i32.load", 4), ("i32.lt_u",), ("br_if", 1),
    ("local.get", 1), ("i32.const", 8), ("i32.add",), ("local.set", 1),
    ("local.get", 2), ("i32.const", 1), ("i32.sub",), ("local.set", 2),
    ("br", 0),
    ("end",),
    ("end",),
    ("local.get", 3), ("local.get", 4), ("i32.store", 0),
    ("i32.const", 0),
    ("end",),
]

WASI = {
    "fd_write": (FD_WRITE, ["i32"]),
    "proc_exit": ([("local.get", 0), ("@halt",), ("end",)], []),
    "fd_close": (ret(0), []),
    "fd_seek": (ret(70), []),
    "fd_fdstat_get": (ret(8), []),
    "fd_prestat_get": (ret(8), []),
    "fd_prestat_dir_name": (ret(8), []),
    "fd_read": (FD_READ, ["i32", "i32"]),
    "args_sizes_get": (store_zero_and_ret([0, 1]), []),
    "environ_sizes_get": (store_zero_and_ret([0, 1]), []),
    "args_get": (ret(0), []),
    "environ_get": (ret(0), []),
    "sched_yield": (ret(0), []),
    "clock_time_get": ([("local.get", 2), ("i64.const", 0), ("i64.store", 0)] + ret(0), []),
    "random_get": ([("local.get", 0), ("i32.const", 0), ("local.get", 1), ("memory.fill",)] + ret(0), []),
}


def synthesize(module_name, name, params, results):
    if module_name in ("wasi_snapshot_preview1", "wasi_unstable") and name in WASI:
        body, extra = WASI[name]
        return body, extra
    return None
