from . import wasm as W
from .sqlgen import V, DIALECTS, M32, to_s32, to_s64
from .fold import fold32, fold64, Trap
from .wasi import synthesize


class CompileError(Exception):
    pass


BINARY = {"eq", "ne", "lt", "gt", "le", "ge", "lt_s", "lt_u", "gt_s", "gt_u", "le_s", "le_u", "ge_s", "ge_u",
          "add", "sub", "mul", "div", "div_s", "div_u", "rem_s", "rem_u", "and", "or", "xor", "shl", "shr_s",
          "shr_u", "rotl", "rotr", "min", "max", "copysign"}

MEMSIZE = {"load": 4, "load8_s": 1, "load8_u": 1, "load16_s": 2, "load16_u": 2, "load32_s": 4, "load32_u": 4,
           "store": 4, "store8": 1, "store16": 2, "store32": 4}

FLOAT_BITS_OPS = {"f32.load", "f64.load", "f32.store", "f64.store", "f32.const", "f64.const",
                  "i32.reinterpret_f32", "i64.reinterpret_f64", "f32.reinterpret_i32", "f64.reinterpret_i64",
                  "f32.abs", "f64.abs", "f32.neg", "f64.neg", "f32.copysign", "f64.copysign"}


class Fn:
    def __init__(self, idx, name, params, results, locals_, body, synthetic=False):
        self.idx = idx
        self.name = name
        self.params = params
        self.results = results
        self.locals = locals_
        self.body = body
        self.synthetic = synthetic
        self.nlocals = len(params) + len(locals_)
        self.maxdepth = 0
        self.cb = 0


class Ctrl:
    __slots__ = ("kind", "height", "np", "nr", "idx", "end", "els", "key", "endkey", "alive_end", "else_live")

    def __init__(self, kind, height, np, nr, idx, end, els):
        self.kind = kind
        self.height = height
        self.np = np
        self.nr = nr
        self.idx = idx
        self.end = end
        self.els = els
        self.alive_end = False
        self.else_live = False


class Seg:
    def __init__(self, sid, fn, pos, kind):
        self.id = sid
        self.fn = fn
        self.pos = pos
        self.kind = kind
        self.incoming = False
        self.cols = None
        self.saved = None
        self.height = None


class State:
    __slots__ = ("locals", "stack", "glob", "m", "ml", "ms", "out", "ip", "jt", "cs", "events", "stores", "ninstr", "dirty")

    def copy(self):
        s = State()
        s.locals = list(self.locals)
        s.stack = list(self.stack)
        s.glob = dict(self.glob)
        s.m = self.m
        s.ml = self.ml
        s.ms = self.ms
        s.out = self.out
        s.ip = self.ip
        s.jt = self.jt
        s.cs = self.cs
        s.events = list(self.events)
        s.stores = list(self.stores)
        s.ninstr = self.ninstr
        s.dirty = set(self.dirty)
        return s


PDMAX = {"sqlite": 17, "postgres": 400, "duckdb": 150}
TMAX = {"sqlite": 6000, "postgres": 6000, "duckdb": 2000}


class Options:
    def __init__(self, tmax=None, dmax=150, hmax=4, ttot=40000, maxi=400, bounds=True, max_pages=None, pdmax=None,
                 dup=0.25, stream=False, rodata=False):
        self.stream = stream
        self.rodata = rodata
        self.dup = dup
        self.pdmax = pdmax
        self.tmax = tmax
        self.dmax = dmax
        self.hmax = hmax
        self.ttot = ttot
        self.maxi = maxi
        self.bounds = bounds
        self.max_pages = max_pages


def blocktype_arity(module, bt):
    if bt[0] == "empty":
        return 0, 0
    if bt[0] == "val":
        return 0, 1
    p, r = module.types[bt[1]]
    return len(p), len(r)


def match_blocks(body):
    ends = {}
    elses = {}
    st = []
    for i, ins in enumerate(body):
        op = ins[0]
        if op in ("block", "loop", "if"):
            st.append(i)
        elif op == "else":
            elses[st[-1]] = i
        elif op == "end":
            if st:
                ends[st.pop()] = i
    return ends, elses


class Compiler:
    def __init__(self, module, dialect="sqlite", export=None, opts=None, entry_args=None, buffer=None):
        self.mod = module
        self.d = DIALECTS[dialect]()
        self.dname = dialect
        self.opts = opts or Options()
        if self.opts.stream and dialect == "duckdb":
            raise CompileError("streamed output needs sqlite or postgres; DuckDB keeps only the last row of the recursion")
        self.export = export
        self.buffer = buffer
        self.fns = {}
        self.segs = []
        self.segkeys = {}
        self.mutglobals = [i for i, g in enumerate(module.globals) if g["mut"]]
        self.nregs = 0
        self.warnings = []
        self.float_ops = set()
        self.uses_out = False
        self.uses_in = False
        self.uses_sjlj = False
        spx = module.exports.get("__stack_pointer")
        if spx is not None and spx[0] == "global" and spx[1] in self.mutglobals:
            self.spg = spx[1]
        else:
            self.spg = self.mutglobals[0] if self.mutglobals else None
        mem = module.mems[0] if module.mems else None
        self.has_mem = mem is not None
        if mem is not None:
            lo, hi = mem["limits"]
            self.init_pages = lo
            self.max_pages = hi if hi is not None else 65536
        else:
            self.init_pages = 0
            self.max_pages = 0
        if self.opts.max_pages is not None:
            self.max_pages = min(self.max_pages, self.opts.max_pages)
        self.ms_const = self.max_pages == self.init_pages
        self.pdmax = self.opts.pdmax or PDMAX[dialect]
        self.ro_hi = 0
        self.ro_img = b""
        if self.opts.rodata:
            segs = [x for x in module.datas if x["mode"] == "active"]
            if not segs:
                raise CompileError("--readonly-data needs a data segment")
            first = min(segs, key=lambda x: x["offset"])
            self.ro_hi = first["offset"] + len(first["bytes"])
            img = bytearray(self.ro_hi)
            img[first["offset"]:self.ro_hi] = first["bytes"]
            self.ro_img = bytes(img)
            if not self.opts.pdmax:
                self.pdmax -= 2
        if self.opts.tmax is None:
            self.opts.tmax = TMAX[dialect]

    def fn(self, idx):
        if idx in self.fns:
            return self.fns[idx]
        f = self.mod.funcs[idx]
        if f.import_ is not None and f.import_[0] == "env" and (f.import_[1].startswith("invoke_") or f.import_[1] == "emscripten_longjmp"):
            fn = Fn(idx, "%s.%s" % f.import_, f.params, f.results, [], self.sjlj_body(f), True)
            self.fns[idx] = fn
            return fn
        if f.import_ is not None:
            syn = synthesize(f.import_[0], f.import_[1], f.params, f.results)
            if syn is None:
                raise CompileError("unsupported import %s.%s" % f.import_)
            body, extra = syn
            fn = Fn(idx, "%s.%s" % f.import_, f.params, f.results, extra, body, True)
        else:
            fn = Fn(idx, f.name or "f%d" % idx, f.params, f.results, f.locals, f.body)
        self.fns[idx] = fn
        return fn

    def sjlj_body(self, f):
        self.uses_sjlj = True
        if f.import_[1] == "emscripten_longjmp":
            exp = self.mod.exports.get("setThrew")
            if exp is None or exp[0] != "func":
                raise CompileError("emscripten_longjmp needs the module to export setThrew")
            if list(f.params) != ["i32", "i32"]:
                raise CompileError("emscripten_longjmp must take (i32, i32)")
            return [("local.get", 0), ("local.get", 1), ("i32.const", 1), ("local.get", 1), ("select",),
                    ("call", exp[1]), ("@unwind",), ("end",)]
        if not f.params or f.params[0] != "i32":
            raise CompileError("%s must take a table index first" % f.import_[1])
        sig = (list(f.params[1:]), list(f.results))
        tidx = None
        for i, t in enumerate(self.mod.types):
            if (list(t[0]), list(t[1])) == sig:
                tidx = i
                break
        if tidx is None:
            self.mod.types.append((tuple(sig[0]), tuple(sig[1])))
            tidx = len(self.mod.types) - 1
        body = [("@jenter",)]
        body += [("local.get", i) for i in range(1, len(f.params))]
        body += [("local.get", 0), ("call_indirect", tidx, 0), ("@jleave",), ("end",)]
        return body

    def table_funcs(self):
        out = []
        for t in self.mod.tables:
            out.append(t["elems"])
        return out

    def callees(self, fn):
        res = set()
        for ins in fn.body:
            if ins[0] == "call":
                res.add(ins[1])
            elif ins[0] == "call_indirect":
                p, r = self.mod.types[ins[1]]
                tbl = self.mod.tables[ins[2]]["elems"] if ins[2] < len(self.mod.tables) else []
                for fi in tbl:
                    if fi is not None and self.mod.types[self.mod.funcs[fi].typeidx] == (p, r):
                        res.add(fi)
            elif ins[0] == "ref.func":
                res.add(ins[1])
        return res

    def make_driver(self):
        exp = self.mod.exports.get(self.export)
        if exp is None or exp[0] != "func":
            names = [n for n, (k, _) in self.mod.exports.items() if k == "func"]
            raise CompileError("no exported function %r (exports: %s)" % (self.export, ", ".join(names)))
        target = self.mod.funcs[exp[1]]
        body = []
        if self.mod.start is not None:
            body.append(("call", self.mod.start))
        for i in range(len(target.params)):
            body.append(("local.get", i))
        body.append(("call", exp[1]))
        body.append(("end",))
        self.target = target
        drv = Fn(-1, "driver", list(target.params), list(target.results), [], body, True)
        self.fns[-1] = drv
        return drv

    def reachable(self, drv):
        seen = {-1}
        work = [drv]
        order = [drv]
        while work:
            f = work.pop()
            for c in sorted(self.callees(f)):
                if c not in seen:
                    seen.add(c)
                    g = self.fn(c)
                    order.append(g)
                    work.append(g)
        return order

    def ftype(self, idx):
        if idx == -1:
            return self.fns[-1].params, self.fns[-1].results
        f = self.mod.funcs[idx]
        return f.params, f.results

    def effect(self, ins):
        op = ins[0]
        if op in ("call", "call_indirect"):
            if op == "call":
                p, r = self.ftype(ins[1])
                return len(p), len(r)
            p, r = self.mod.types[ins[1]]
            return len(p) + 1, len(r)
        if op in ("i32.const", "i64.const", "f32.const", "f64.const", "local.get", "global.get", "memory.size",
                  "ref.null", "ref.func", "table.size"):
            return 0, 1
        if op in ("local.set", "global.set", "drop", "br_if", "@halt"):
            return 1, 0
        if op in ("local.tee", "nop", "data.drop", "elem.drop", "@jenter", "@jleave", "@unwind"):
            return 0, 0
        if op == "select":
            return 3, 1
        if op in ("memory.fill", "memory.copy", "memory.init", "table.init", "table.copy", "table.fill"):
            return 3, 0
        if op == "@out":
            return 2, 0
        if op == "@in":
            return 2, 1
        if op == "memory.grow":
            return 1, 1
        if op == "table.grow":
            return 2, 1
        if op == "table.get":
            return 1, 1
        if op == "table.set":
            return 2, 0
        if op == "ref.is_null":
            return 1, 1
        if ".load" in op:
            return 1, 1
        if ".store" in op:
            return 2, 0
        if "trunc_sat" in op:
            return 1, 1
        suf = op.split(".", 1)[1]
        if suf in BINARY:
            return 2, 1
        return 1, 1

    def liveness(self, fn, ends, elses):
        body = fn.body
        n = len(body)
        succ = [None] * n
        use = [0] * n
        defs = [0] * n
        ctrl = []
        for i, ins in enumerate(body):
            op = ins[0]
            nxt = [i + 1] if i + 1 < n else []
            if op in ("block", "loop", "if"):
                ctrl.append((op, i))
                if op == "if":
                    e = elses.get(i)
                    succ[i] = [i + 1, (e + 1) if e is not None else ends[i]]
                else:
                    succ[i] = nxt
                continue
            if op == "else":
                k, j = ctrl[-1]
                succ[i] = [ends[j] + 1] if ends[j] + 1 < n else []
                continue
            if op == "end":
                if ctrl:
                    ctrl.pop()
                succ[i] = nxt
                continue

            def target(lbl):
                if lbl >= len(ctrl):
                    return None
                k, j = ctrl[-1 - lbl]
                if k == "loop":
                    return j + 1
                return ends[j] + 1 if ends[j] + 1 < n else None

            if op == "br":
                t = target(ins[1])
                succ[i] = [t] if t is not None else []
            elif op == "br_if":
                t = target(ins[1])
                succ[i] = nxt + ([t] if t is not None else [])
            elif op == "br_table":
                ts = set()
                for lbl in list(ins[1]) + [ins[2]]:
                    t = target(lbl)
                    if t is not None:
                        ts.add(t)
                succ[i] = sorted(ts)
            elif op in ("return", "unreachable", "@halt", "@unwind"):
                succ[i] = []
            else:
                succ[i] = nxt
                if op == "local.get":
                    use[i] = 1 << ins[1]
                elif op in ("local.set", "local.tee"):
                    defs[i] = 1 << ins[1]
        live = [0] * (n + 1)
        changed = True
        while changed:
            changed = False
            for i in range(n - 1, -1, -1):
                out = 0
                for s in succ[i]:
                    out |= live[s]
                v = use[i] | (out & ~defs[i])
                if v != live[i]:
                    live[i] = v
                    changed = True
        return live

    def seg(self, fn, key, pos, kind="label"):
        k = (fn.idx, key)
        if k in self.segkeys:
            return self.segkeys[k]
        s = Seg(len(self.segs), fn, pos, kind)
        self.segs.append(s)
        self.segkeys[k] = s
        return s

    def compile(self):
        drv = self.make_driver()
        fns = self.reachable(drv)
        self.order = fns
        for f in fns:
            f.maxdepth = self.analyze(f)
            f.nregs = f.nlocals + f.maxdepth
            self.nregs = max(self.nregs, f.nregs, len(f.params), len(f.results))
        calls = {f.idx: self.callees(f) for f in fns}
        cb = {f.idx: max(f.nregs, len(f.params), len(f.results)) for f in fns}
        changed = True
        while changed:
            changed = False
            for f in fns:
                for c in calls[f.idx]:
                    if cb[c] > cb[f.idx]:
                        cb[f.idx] = cb[c]
                        changed = True
        for f in fns:
            f.cb = cb[f.idx]
        for f in fns:
            f.entry = self.seg(f, "entry", 0, "entry")
        for f in fns:
            self.compile_fn(f)
        if self.float_ops:
            self.warnings.append("%d kinds of float instructions (%s) are compiled as traps; the query fails only if one runs" % (
                len(self.float_ops), ", ".join(sorted(self.float_ops)[:6]) + (", ..." if len(self.float_ops) > 6 else "")))
        return self.assemble()

    def reg(self, i):
        return "r%d" % i

    def regv(self, i):
        return self.d.col("r%d" % i)

    def plain_state(self, fn, height):
        d = self.d
        st = State()
        st.locals = [self.regv(i) for i in range(fn.nlocals)]
        st.stack = [self.regv(fn.nlocals + i) for i in range(height)]
        st.glob = {g: d.col("g%d" % g) for g in self.mutglobals}
        st.m = d.col("m", blob=True)
        st.ml = d.col("ml")
        st.ms = d.const(self.init_pages) if self.ms_const else d.col("ms")
        st.out = d.mk(d.blob_lit(b""), [], blob=True) if self.opts.stream else d.col("o", blob=True)
        st.ip = d.col("ip")
        st.jt = d.col("jt")
        st.cs = d.col("cs")
        st.events = []
        st.stores = []
        st.ninstr = 0
        st.dirty = set()
        return st

    def analyze(self, fn):
        body = fn.body
        n = len(body)
        ends, elses = match_blocks(body)
        height = [None] * (n + 1)
        encl = [()] * (n + 1)
        binfo = {}
        info = []
        h = 0
        dead = False
        mx = 0
        for i, ins in enumerate(body):
            encl[i] = tuple(x[0] for x in info)
            height[i] = None if dead else h
            if not dead and h > mx:
                mx = h
            op = ins[0]
            if op in ("block", "loop", "if"):
                np_, nr = blocktype_arity(self.mod, ins[1])
                if op == "if" and not dead:
                    h -= 1
                base = None if dead else h - np_
                info.append((i, base, np_, nr))
                binfo[i] = Ctrl(op, base, np_, nr, i, ends[i], elses.get(i))
                continue
            if op == "else":
                _, base, np_, nr = info[-1]
                dead = base is None
                if not dead:
                    h = base + np_
                continue
            if op == "end":
                if info:
                    _, base, np_, nr = info.pop()
                    dead = base is None
                    if not dead:
                        h = base + nr
                continue
            if dead:
                continue
            if op in ("br", "br_table", "return", "unreachable", "@halt", "@unwind"):
                dead = True
                continue
            pops, pushes = self.effect(ins)
            h += pushes - pops
            if h > mx:
                mx = h
        encl[n] = ()
        fn.height = height
        fn.encl = encl
        fn.binfo = binfo
        fn.ends = ends
        fn.elses = elses
        return mx + 2

    def compile_fn(self, fn):
        self.f = fn
        body = fn.body
        self.ends = fn.ends
        self.elses = fn.elses
        self.live = self.liveness(fn, fn.ends, fn.elses)
        targeted = set()
        for i, ins in enumerate(body):
            op = ins[0]
            if op in ("br", "br_if", "br_table"):
                lbls = [ins[1]] if op != "br_table" else list(ins[1]) + [ins[2]]
                en = fn.encl[i]
                for lbl in lbls:
                    if lbl < len(en):
                        targeted.add(en[-1 - lbl])
        self.targeted = targeted
        self.budget = int(len(body) * self.opts.dup) + 300
        self.work = []
        st = self.plain_state(fn, 0)
        for i in range(len(fn.params), fn.nlocals):
            st.locals[i] = self.d.const(0)
            st.dirty.add(i)
        self.work.append((fn.entry, st, 0))
        while self.work:
            seg, st, pos = self.work.pop()
            if seg.cols is not None:
                continue
            self.process(seg, st, pos)

    def pseg(self, pos):
        k = (self.f.idx, ("P", pos))
        if k in self.segkeys:
            return self.segkeys[k]
        s = self.seg(self.f, ("P", pos), pos, "label")
        s.height = self.f.height[pos]
        self.work.append((s, None, pos))
        return s

    def process(self, seg, st, pos):
        fn = self.f
        body = fn.body
        self.cur = seg
        if st is None:
            st = self.plain_state(fn, fn.height[pos])
        self.st = st
        self.ctrl = [fn.binfo[b] for b in fn.encl[pos]]
        while True:
            ins = body[pos]
            op = ins[0]
            self.budget -= 1
            if op in ("block", "loop", "if", "else", "end"):
                pos = self.control(pos, ins)
                if pos is None:
                    return
                continue
            snap = self.st.copy()
            self.worst = (0, 0, 0, 0)
            term = self.instr(pos, ins)
            if term is None:
                if self.over_limit() and snap.ninstr > 0:
                    self.st = snap
                    cut = self.pseg(pos)
                    self.finish(self.label_assign(cut, pos, len(self.st.stack), []))
                    return
                self.st.ninstr += 1
                pos += 1
                continue
            if term is True:
                return
            pos = term

    def can_continue(self):
        return self.budget > 0 and self.st.ninstr < self.opts.maxi // 2 and not self.over_limit()

    def goto(self, tpos, h, vals):
        st = self.st
        if self.can_continue():
            st.stack = st.stack[:h] + list(vals)
            self.ctrl = [self.f.binfo[b] for b in self.f.encl[tpos]]
            st.ninstr += 1
            return tpos
        self.finish(self.label_assign(self.pseg(tpos), tpos, h, vals))
        return True

    def over_limit(self):
        o = self.opts
        t, dep, h, pd = self.worst
        if t > o.tmax or dep > o.dmax or h > o.hmax or pd > self.pdmax or self.st.ninstr >= o.maxi:
            return True
        total = sum(len(e[1].sql) for e in self.st.events)
        for i in self.st.dirty:
            total += len(self.st.locals[i].sql)
        for v in self.st.stack:
            if v.col is None:
                total += len(v.sql)
        total += len(self.st.m.sql) + len(self.st.out.sql)
        return total > o.ttot

    def track(self, v):
        w = self.worst
        self.worst = (max(w[0], len(v.sql)), max(w[1], v.depth), max(w[2], v.heavy), max(w[3], v.pd))
        return v

    def control(self, pos, ins):
        op = ins[0]
        fn = self.f
        st = self.st
        if op in ("block", "loop"):
            self.ctrl.append(fn.binfo[pos])
            return pos + 1
        if op == "if":
            cond = st.stack.pop()
            c = fn.binfo[pos]
            params = st.stack[c.height:]
            tpos = (c.els + 1) if c.els is not None else c.end + 1
            if cond.const is not None:
                if cond.const:
                    self.ctrl.append(c)
                    return pos + 1
                if c.els is not None:
                    self.ctrl.append(c)
                r = self.goto(tpos, c.height, params)
                return None if r is True else r
            a = self.label_assign(self.pseg(tpos), tpos, c.height, params)
            st.events.append(("exit", self.notb(cond), a))
            self.track(cond)
            self.ctrl.append(c)
            return pos + 1
        if op == "else":
            c = self.ctrl.pop()
            vals = st.stack[len(st.stack) - c.nr:] if c.nr else []
            r = self.goto(c.end + 1, c.height, vals)
            return None if r is True else r
        if not self.ctrl:
            self.do_return()
            return None
        c = self.ctrl.pop()
        if c.kind != "loop" and self.budget <= 0 and (c.idx in self.targeted or c.kind == "if"):
            vals = st.stack[len(st.stack) - c.nr:] if c.nr else []
            self.finish(self.label_assign(self.pseg(pos + 1), pos + 1, c.height, vals))
            return None
        return pos + 1

    def notb(self, v):
        d = self.d
        if v.const is not None:
            return d.const(int(not v.const))
        return d.mk("(NOT %s)" % d.bval(v), [v], isbool=True)

    def common(self, a, skip=()):
        st = self.st
        for g in self.mutglobals:
            a["g%d" % g] = st.glob[g]
        a["m"] = st.m
        a["ml"] = st.ml
        if not self.ms_const:
            a["ms"] = st.ms
        a["o"] = st.out
        a["ip"] = st.ip
        a["jt"] = st.jt
        if "cs" not in skip:
            a["cs"] = st.cs

    def label_assign(self, seg, tpos, h, vals):
        fn = self.f
        st = self.st
        live = self.live[tpos] if tpos < len(self.live) else 0
        a = {}
        for i in range(fn.nlocals):
            if (live >> i) & 1:
                a[self.reg(i)] = st.locals[i]
        for dpt in range(h):
            a[self.reg(fn.nlocals + dpt)] = st.stack[dpt]
        for j, v in enumerate(vals):
            a[self.reg(fn.nlocals + h + j)] = v
        self.common(a)
        a["pc"] = self.d.const(seg.id)
        seg.incoming = True
        return a

    def ret_assign(self):
        st = self.st
        k = len(self.f.results)
        vals = st.stack[len(st.stack) - k:] if k else []
        a = {self.reg(j): v for j, v in enumerate(vals)}
        self.common(a)
        a["pc"] = self.d.mk(self.d.cs_get(st.cs.sql, 0), [st.cs])
        return a

    def do_return(self):
        self.finish(self.ret_assign())

    def label_target(self, lbl):
        if lbl >= len(self.ctrl):
            return None
        c = self.ctrl[-1 - lbl]
        if c.kind == "loop":
            return c.idx + 1, c.height, c.np
        return c.end + 1, c.height, c.nr

    def branch_assign(self, lbl):
        t = self.label_target(lbl)
        if t is None:
            return self.ret_assign()
        tpos, h, ar = t
        st = self.st
        vals = st.stack[len(st.stack) - ar:] if ar else []
        return self.label_assign(self.pseg(tpos), tpos, h, vals)

    def finish(self, final):
        seg = self.cur
        st = self.st
        events = st.events
        cols = {}
        names = set(final)
        for e in events:
            if e[0] == "exit":
                names.update(e[2])
        d = self.d
        for name in names:
            if name == "pc":
                continue
            same = d.col(name)
            if name == "o" and self.opts.stream:
                same = d.mk(d.blob_lit(b""), [], blob=True)
            arms = []
            for e in events:
                if e[0] == "exit":
                    arms.append((e[1], e[2].get(name, same)))
            els = final.get(name, same)
            while arms and arms[-1][1].sql == els.sql:
                arms.pop()
            if not arms:
                if els.sql == name:
                    continue
                cols[name] = els
                continue
            sql = "CASE " + " ".join("WHEN %s THEN %s" % (d.bval(c), self.cval(v)) for c, v in arms) + " ELSE %s END" % self.cval(els)
            cols[name] = V(sql, blob=els.blob)
        parts = []
        pend = []
        for e in events:
            if e[0] == "guard":
                pend.append(e)
                continue
            if pend:
                parts.append(self.guard_arm(pend))
                pend = []
            parts.append("WHEN %s THEN %s" % (d.bval(e[1]), self.cval(e[2]["pc"])))
        if pend:
            parts.append(self.guard_arm(pend))
        pcv = final["pc"]
        if parts:
            cols["pc"] = V("CASE " + " ".join(parts) + " ELSE %s END" % self.cval(pcv))
        else:
            cols["pc"] = pcv
        seg.cols = cols

    def cval(self, v):
        if v.blob:
            return v.sql
        return self.d.ival(v)

    def guard_arm(self, gs):
        d = self.d
        msgs = []
        for g in gs:
            if g[2] not in msgs:
                msgs.append(g[2])
        cond = " OR ".join(d.bval(g[1]) for g in gs)
        return "WHEN %s THEN %s" % (cond, d.trap(" / ".join(msgs)))

    def guard(self, cond, msg):
        if cond.const is not None:
            if not cond.const:
                return
        self.st.events.append(("guard", cond, msg))
        self.track(cond)

    def push(self, v):
        self.st.stack.append(self.track(v))

    def pop(self):
        return self.st.stack.pop()

    def instr(self, pos, ins):
        op = ins[0]
        st = self.st
        d = self.d
        if op == "nop":
            return None
        if op in ("i32.const", "f32.const"):
            self.push(d.const(ins[1]))
            return None
        if op in ("i64.const", "f64.const"):
            self.push(d.const(ins[1]))
            return None
        if op == "local.get":
            self.push(st.locals[ins[1]])
            return None
        if op == "local.set":
            st.locals[ins[1]] = self.pop()
            st.dirty.add(ins[1])
            return None
        if op == "local.tee":
            st.locals[ins[1]] = st.stack[-1]
            st.dirty.add(ins[1])
            return None
        if op == "global.get":
            g = self.mod.globals[ins[1]]
            if g["mut"]:
                self.push(st.glob[ins[1]])
            else:
                if g["init"] is None:
                    raise CompileError("imported globals are not supported")
                self.push(d.const(g["init"]))
            return None
        if op == "global.set":
            st.glob[ins[1]] = self.pop()
            return None
        if op == "drop":
            self.pop()
            return None
        if op == "select":
            c = self.pop()
            b = self.pop()
            a = self.pop()
            if c.const is not None:
                self.push(a if c.const else b)
            elif a.sql == b.sql:
                self.push(a)
            else:
                self.push(d.mk("(CASE WHEN %s THEN %s ELSE %s END)" % (d.bval(c), d.ival(a), d.ival(b)), [a, b, c]))
            return None
        if op == "br":
            t = self.label_target(ins[1])
            if t is None:
                self.do_return()
                return True
            tpos, h, ar = t
            vals = st.stack[len(st.stack) - ar:] if ar else []
            return self.goto(tpos, h, vals)
        if op == "br_if":
            c = self.pop()
            if c.const is not None:
                if c.const:
                    return self.instr(pos, ("br", ins[1]))
                return None
            a = self.branch_assign(ins[1])
            st.events.append(("exit", c, a))
            self.track(c)
            return None
        if op == "br_table":
            idx = self.pop()
            labels = list(ins[1])
            if idx.const is not None:
                k = idx.const
                self.finish(self.branch_assign(labels[k] if k < len(labels) else ins[2]))
                return True
            groups = {}
            for k, lbl in enumerate(labels):
                if lbl != ins[2]:
                    groups.setdefault(lbl, []).append(k)
            for lbl, ks in groups.items():
                cond = d.mk("(%s IN (%s))" % (d.ival(idx), ", ".join(map(str, ks))), [idx], isbool=True)
                st.events.append(("exit", cond, self.branch_assign(lbl)))
            self.finish(self.branch_assign(ins[2]))
            return True
        if op == "return":
            self.do_return()
            return True
        if op == "unreachable":
            self.finish({"pc": V(d.trap("unreachable"))})
            return True
        if op == "@halt":
            code = self.pop()
            a = {"r0": code}
            self.common(a)
            a["pc"] = d.const(-1)
            self.finish(a)
            return True
        if op == "call":
            p, r = self.ftype(ins[1])
            callee = self.fns[ins[1]]
            self.do_call(pos, len(p), len(r), d.const(callee.entry.id), callee.cb, [])
            return True
        if op == "call_indirect":
            p, r = self.mod.types[ins[1]]
            idx = self.pop()
            tbl = self.mod.tables[ins[2]]["elems"] if ins[2] < len(self.mod.tables) else []
            ok = []
            cb = max(len(p), len(r))
            for k, fi in enumerate(tbl):
                if fi is not None and self.mod.types[self.mod.funcs[fi].typeidx] == (p, r):
                    ok.append((k, self.fns[fi]))
                    cb = max(cb, self.fns[fi].cb)
            if idx.const is not None:
                hit = [x for x in ok if x[0] == idx.const]
                if not hit:
                    self.finish({"pc": V(d.trap("indirect call"))})
                    return True
                self.do_call(pos, len(p), len(r), d.const(hit[0][1].entry.id), cb, [])
                return True
            if not ok:
                self.finish({"pc": V(d.trap("indirect call"))})
                return True
            iv = d.ival(idx)
            okset = ", ".join(str(k) for k, _ in ok)
            bad = d.mk("(%s NOT IN (%s))" % (iv, okset), [idx], isbool=True)
            pcsql = "CASE %s %s END" % (iv, " ".join("WHEN %d THEN %d" % (k, f.entry.id) for k, f in ok))
            self.guard(bad, "indirect call")
            self.do_call(pos, len(p), len(r), d.mk(pcsql, [idx]), cb, [])
            return True
        if op == "@jenter":
            sp = st.glob[self.spg] if self.spg is not None else d.const(0)
            st.cs = self.track(d.mk(d.cs_push(st.cs.sql, [st.jt.sql, d.ival(sp)]), [st.cs, st.jt, sp]))
            st.jt = self.track(d.mk(d.cs_len(st.cs.sql), [st.cs]))
            return None
        if op == "@jleave":
            cs0 = st.cs
            st.jt = self.track(d.mk(d.cs_get(cs0.sql, 1), [cs0]))
            st.cs = self.track(d.mk(d.cs_pop(cs0.sql, 2), [cs0]))
            return None
        if op == "@unwind":
            none = d.mk("(%s = 0)" % st.jt.sql, [st.jt], isbool=True)
            self.guard(none, "longjmp without a matching setjmp")
            a = {}
            self.common(a)
            if self.spg is not None:
                a["g%d" % self.spg] = self.track(d.mk(d.cs_at(st.cs.sql, "%s - 1" % st.jt.sql), [st.cs, st.jt]))
            a["cs"] = self.track(d.mk(d.cs_trunc(st.cs.sql, "%s + 1" % st.jt.sql), [st.cs, st.jt]))
            a["pc"] = d.mk(d.cs_at(st.cs.sql, st.jt.sql), [st.cs, st.jt])
            self.finish(a)
            return True
        if op == "@out":
            ln = self.pop()
            ptr = self.pop()
            self.uses_out = True
            self.bounds(ptr, ln)
            chunk = self.mem_range(st.m, st.ml, ptr, ln)
            if self.opts.stream and st.out.sql == d.blob_lit(b""):
                st.out = self.track(d.mk(chunk, [st.m, st.ml, ptr, ln], blob=True))
            else:
                st.out = self.track(d.mk(d.cat(chunk, st.out.sql), [st.m, st.ml, ptr, ln, st.out], blob=True))
            st.stores.append(None)
            return None
        if op == "@in":
            ln = self.pop()
            ptr = self.pop()
            self.uses_in = True
            self.bounds(ptr, ln)
            inb = "(SELECT w2s_b FROM w2s_in)"
            inn = "(SELECT w2s_n FROM w2s_in)"
            lo = "min" if d.name == "sqlite" else "least"
            avail = self.track(d.mk("%s(%s, %s - %s)" % (lo, d.ival(ln), inn, st.ip.sql), [ln, st.ip]))
            chunk = d.readrange(inb, inn, st.ip.sql, avail.sql)
            mcol = st.m.col is not None
            self.ro_guard(ptr)
            pp = self.phys(ptr)
            newm = d.store(st.m.sql, mcol, st.ml.sql, d.ival(pp), avail.sql, chunk)
            st.m = self.track(d.mk(newm, [st.m, st.ml, pp, avail, st.ip], heavy=1, blob=True))
            st.ml = self.track(d.mk(d.gt0max(st.ml.sql, "%s + %s" % (d.ival(pp), avail.sql)), [st.ml, pp, avail]))
            st.ip = self.track(d.mk("(%s + %s)" % (st.ip.sql, avail.sql), [st.ip, avail]))
            st.stores.append(None)
            self.push(avail)
            return None
        if op == "memory.size":
            self.push(st.ms)
            return None
        if op == "memory.grow":
            delta = self.pop()
            over = d.mk("(%s + %s > %d)" % (st.ms.sql, d.ival(delta), self.max_pages), [st.ms, delta], isbool=True)
            if self.ms_const:
                self.push(d.mk("(CASE WHEN %s = 0 THEN %d ELSE 4294967295 END)" % (d.ival(delta), self.init_pages), [delta]))
                return None
            res = d.mk("(CASE WHEN %s THEN 4294967295 ELSE %s END)" % (over.sql, st.ms.sql), [over, st.ms])
            st.ms = self.track(d.mk("(CASE WHEN %s THEN %s ELSE %s + %s END)" % (over.sql, st.ms.sql, st.ms.sql, d.ival(delta)), [over, st.ms, delta]))
            self.push(res)
            return None
        if op == "memory.fill":
            n = self.pop()
            val = self.pop()
            dst = self.pop()
            self.bounds(dst, n)
            vv = self.binop32("and", val, d.const(255))
            mcol = st.m.col is not None
            self.ro_guard(dst)
            pd = self.phys(dst)
            newm = d.fill(st.m.sql, mcol, st.ml.sql, d.ival(pd), d.ival(n), d.ival(vv))
            st.m = self.track(d.mk(newm, [st.m, st.ml, pd, n, vv], heavy=1, blob=True))
            st.ml = self.track(d.mk(d.gt0max(st.ml.sql, "%s + %s" % (d.ival(pd), d.ival(n))), [st.ml, pd, n]))
            st.stores.append(None)
            return None
        if op == "memory.copy":
            n = self.pop()
            src = self.pop()
            dst = self.pop()
            self.bounds(src, n)
            self.bounds(dst, n)
            chunk = self.mem_range(st.m, st.ml, src, n)
            mcol = st.m.col is not None
            self.ro_guard(dst)
            pd = self.phys(dst)
            newm = d.store(st.m.sql, mcol, st.ml.sql, d.ival(pd), d.ival(n), chunk)
            st.m = self.track(d.mk(newm, [st.m, st.ml, pd, n, src, st.m], heavy=1, blob=True))
            st.ml = self.track(d.mk(d.gt0max(st.ml.sql, "%s + %s" % (d.ival(pd), d.ival(n))), [st.ml, pd, n]))
            st.stores.append(None)
            return None
        if op == "memory.init":
            n = self.pop()
            src = self.pop()
            dst = self.pop()
            data = self.mod.datas[ins[1]]["bytes"]
            over = d.mk("(%s + %s > %d)" % (d.ival(src), d.ival(n), len(data)), [src, n], isbool=True)
            self.guard(over, "out of bounds memory access")
            self.bounds(dst, n)
            lit = d.blob_lit(bytes(reversed(data)))
            chunk = d.readrange(lit, str(len(data)), d.ival(src), d.ival(n))
            mcol = st.m.col is not None
            self.ro_guard(dst)
            pd = self.phys(dst)
            newm = d.store(st.m.sql, mcol, st.ml.sql, d.ival(pd), d.ival(n), chunk)
            st.m = self.track(d.mk(newm, [st.m, st.ml, pd, n, src], heavy=1, blob=True))
            st.ml = self.track(d.mk(d.gt0max(st.ml.sql, "%s + %s" % (d.ival(pd), d.ival(n))), [st.ml, pd, n]))
            st.stores.append(None)
            return None
        if op == "data.drop":
            return None
        ty, name = op.split(".", 1)
        if name.startswith("load") or name.startswith("store"):
            return self.memop(ty, name, ins[1])
        if op in FLOAT_BITS_OPS or op in ("i32.reinterpret_f32", "f32.reinterpret_i32"):
            return self.floatbits(ty, name)
        if ty in ("f32", "f64") or "_f32" in name or "_f64" in name or "trunc_sat" in name:
            return self.floatop(op)
        if ty == "i32":
            return self.i32op(name)
        if ty == "i64":
            return self.i64op(name)
        raise CompileError("unsupported instruction %s" % op)

    def floatbits(self, ty, name):
        d = self.d
        if name.startswith("reinterpret"):
            return None
        a = None
        if name == "copysign":
            b = self.pop()
            a = self.pop()
            if ty == "f32":
                self.push(self.binop32("or", self.binop32("and", a, d.const(0x7FFFFFFF)), self.binop32("and", b, d.const(0x80000000))))
            else:
                self.push(self.binop64("or", self.binop64("and", a, d.const((1 << 63) - 1)), self.binop64("and", b, d.const(-(1 << 63)))))
            return None
        a = self.pop()
        if ty == "f32":
            if name == "abs":
                self.push(self.binop32("and", a, d.const(0x7FFFFFFF)))
            else:
                self.push(self.binop32("xor", a, d.const(0x80000000)))
        else:
            if name == "abs":
                self.push(self.binop64("and", a, d.const((1 << 63) - 1)))
            else:
                self.push(self.binop64("xor", a, d.const(-(1 << 63))))
        return None

    def floatop(self, op):
        if getattr(self, "softfloat", None) is not None and op in self.softfloat:
            return self.softcall(op)
        pops, pushes = self.effect((op,))
        args = [self.pop() for _ in range(pops)]
        self.guard(self.d.const(1), "unsupported float operation %s" % op)
        for _ in range(pushes):
            self.push(self.d.const(0))
        self.float_ops.add(op)
        return None

    def phys(self, ea):
        d = self.d
        if not self.ro_hi:
            return ea
        if ea.const is not None:
            return d.const(ea.const - self.ro_hi)
        return d.mk("(%s - %d)" % (d.ival(ea), self.ro_hi), [ea])

    def ro_guard(self, ea):
        if not self.ro_hi:
            return
        d = self.d
        if ea.const is not None:
            if ea.const < self.ro_hi:
                self.guard(d.const(1), "write to read-only data")
            return
        self.guard(d.mk("(%s < %d)" % (d.ival(ea), self.ro_hi), [ea], isbool=True), "write to read-only data")

    def ro_src(self):
        return "(SELECT w2s_r FROM w2s_ro)"

    def mem_load(self, m, ml, ea, nb):
        d = self.d
        if not self.ro_hi:
            return d.mk(d.load(m.sql, ml.sql, d.ival(ea), nb), [m, ml, ea, ea])
        if ea.const is not None:
            if ea.const + nb <= self.ro_hi:
                return d.const(int.from_bytes(self.ro_img[ea.const:ea.const + nb], "little"))
            if ea.const >= self.ro_hi:
                return d.mk(d.load(m.sql, ml.sql, str(ea.const - self.ro_hi), nb), [m, ml])
        p = self.phys(ea)
        ro = d.load(self.ro_src(), str(self.ro_hi), d.ival(ea), nb)
        rw = d.load(m.sql, ml.sql, d.ival(p), nb)
        return d.mk("(CASE WHEN %s < %d THEN %s ELSE %s END)" % (d.ival(ea), self.ro_hi, ro, rw), [m, ml, ea, ea, p, p], heavy=1)

    def mem_range(self, m, ml, ptr, ln):
        d = self.d
        if not self.ro_hi:
            return d.readrange(m.sql, ml.sql, d.ival(ptr), d.ival(ln))
        p = self.phys(ptr)
        ro = d.readrange(self.ro_src(), str(self.ro_hi), d.ival(ptr), d.ival(ln))
        rw = d.readrange(m.sql, ml.sql, d.ival(p), d.ival(ln))
        return "(CASE WHEN %s < %d THEN %s ELSE %s END)" % (d.ival(ptr), self.ro_hi, ro, rw)

    def bounds(self, addr, n):
        if not self.opts.bounds or not self.has_mem:
            return
        d = self.d
        st = self.st
        if addr.const is not None and n.const is not None and st.ms.const is not None:
            if addr.const + n.const > st.ms.const * 65536:
                self.guard(d.const(1), "out of bounds memory access")
            return
        if addr.const is not None and n.const is not None and addr.const + n.const <= self.init_pages * 65536:
            return
        cond = d.mk("(%s + %s > %s * 65536)" % (d.ival(addr), d.ival(n), st.ms.sql), [addr, n, st.ms], isbool=True)
        self.guard(cond, "out of bounds memory access")

    def memop(self, ty, name, off):
        d = self.d
        st = self.st
        if not self.has_mem:
            raise CompileError("memory instruction without a memory")
        nb = 8 if ty in ("i64", "f64") and name in ("load", "store") else MEMSIZE[name]
        if name.startswith("store"):
            val = self.pop()
        addr = self.pop()
        if addr.const is not None:
            key = ""
            eoff = addr.const + off
            ea = d.const(eoff)
        else:
            key = addr.sql
            eoff = off
            ea = d.mk("(%s + %d)" % (d.ival(addr), off), [addr]) if off else addr
        self.bounds(ea, d.const(nb))
        if name.startswith("store"):
            if nb < 8 and ty in ("i64", "f64"):
                vm = self.binop64("and", val, d.const((1 << (8 * nb)) - 1))
            elif nb < 4:
                vm = self.binop32("and", val, d.const((1 << (8 * nb)) - 1))
            else:
                vm = val
            byts = d.hexbytes(d.ival(vm), nb)
            mcol = st.m.col is not None
            self.ro_guard(ea)
            pa = self.phys(ea)
            newm = d.store(st.m.sql, mcol, st.ml.sql, d.ival(pa), nb, byts)
            prev = (st.m, st.ml)
            st.m = self.track(d.mk(newm, [st.m, st.ml, pa, vm], heavy=1, blob=True))
            if pa.const is not None:
                nml = d.const(max(pa.const + nb, st.ml.const)) if st.ml.const is not None else d.mk(d.gt0max(st.ml.sql, str(pa.const + nb)), [st.ml])
            else:
                nml = d.mk(d.gt0max(st.ml.sql, "%s + %d" % (d.ival(pa), nb)), [st.ml, pa])
            st.ml = self.track(nml)
            st.stores.append((key, eoff, nb, vm, prev))
            return None
        m, ml = st.m, st.ml
        fwd = None
        for e in reversed(st.stores):
            if e is None:
                break
            k, so, sn, sv, prev = e
            if k != key:
                break
            if so == eoff and sn == nb:
                fwd = sv
                break
            if so + sn <= eoff or eoff + nb <= so:
                m, ml = prev
                continue
            m, ml = st.m, st.ml
            break
        if fwd is not None:
            raw = fwd
        else:
            raw = self.mem_load(m, ml, ea, nb)
        self.push(self.extend_load(ty, name, raw, nb))
        return None

    def extend_load(self, ty, name, raw, nb):
        d = self.d
        signed = name.endswith("_s")
        if not signed:
            return raw
        bits = 8 * nb
        half = 1 << (bits - 1)
        mask = (1 << bits) - 1
        if raw.const is not None:
            v = raw.const & mask
            v = v - (1 << bits) if v >= half else v
            return d.const(v & M32 if ty == "i32" else v)
        sx = "((((%s & %d) + %d) & %d) - %d)" % (d.ival(raw), mask, half, mask, half)
        if ty == "i32":
            sx = "(%s & 4294967295)" % sx
        return d.mk(sx, [raw])

    def do_call(self, pos, np_, nr, entry, cb, extra):
        fn = self.f
        st = self.st
        d = self.d
        args = st.stack[len(st.stack) - np_:] if np_ else []
        below = st.stack[:len(st.stack) - np_]
        live = self.live[pos + 1] if pos + 1 < len(self.live) else 0
        saved = []
        a = {}
        for i in range(fn.nlocals):
            if (live >> i) & 1:
                if i < cb:
                    saved.append(("l", i, st.locals[i]))
                else:
                    a[self.reg(i)] = st.locals[i]
        for dpt, v in enumerate(below):
            ri = fn.nlocals + dpt
            if ri < cb:
                saved.append(("s", dpt, v))
            else:
                a[self.reg(ri)] = v
        for j, v in enumerate(args):
            a[self.reg(j)] = v
        if fn.synthetic and fn.name.startswith("env.invoke_") and saved:
            raise CompileError("internal: %s keeps values across its call" % fn.name)
        ckey = (fn.idx, ("cont", pos))
        fresh = ckey not in self.segkeys
        cont = self.seg(fn, ("cont", pos), pos + 1, "cont")
        cont.saved = [(k, i) for k, i, _ in saved]
        cont.height = len(below)
        cont.nres = nr
        cont.incoming = True
        vals = [d.ival(v) for _, _, v in saved] + [str(cont.id)]
        self.common(a)
        a["cs"] = self.track(d.mk(d.cs_push(st.cs.sql, vals), [st.cs] + [v for _, _, v in saved]))
        a["pc"] = entry
        self.finish(a)
        cst = self.plain_state(fn, len(below))
        k = len(saved)
        cs0 = cst.cs
        for j, (kind, i) in enumerate(cont.saved):
            v = d.mk(d.cs_get(cs0.sql, k - j), [cs0])
            if kind == "l":
                cst.locals[i] = v
                cst.dirty.add(i)
            else:
                cst.stack[i] = v
        for j in range(nr):
            cst.stack.append(self.regv(j))
        cst.cs = d.mk(d.cs_pop(cs0.sql, k + 1), [cs0])
        if fresh:
            self.work.append((cont, cst, pos + 1))

    def binop32(self, name, a, b):
        d = self.d
        if a.const is not None and b.const is not None:
            try:
                return d.const(fold32(name, a.const, b.const))
            except Trap as t:
                self.guard(d.const(1), str(t))
                return d.const(0)
        A = d.ival(a)
        B = d.ival(b)
        args = [a, b]
        ca, cb = a.const, b.const
        if name == "add":
            if cb == 0:
                return a
            return d.mk("((%s + %s) & 4294967295)" % (A, B), args)
        if name == "sub":
            if cb == 0:
                return a
            return d.mk("((%s - %s) & 4294967295)" % (A, B), args)
        if name == "mul":
            return d.mk(d.i32_mul(A, B, ca, cb), args)
        if name == "and":
            if cb == 0xFFFFFFFF:
                return a
            return d.mk("(%s & %s)" % (A, B), args)
        if name == "or":
            if cb == 0:
                return a
            return d.mk("(%s | %s)" % (A, B), args)
        if name == "xor":
            if cb == 0:
                return a
            if cb == 0xFFFFFFFF:
                return d.mk("(4294967295 - %s)" % A, [a])
            return d.mk(d.xor(A, B), args)
        if name in ("shl", "shr_u", "shr_s", "rotl", "rotr"):
            if cb is not None:
                k = cb & 31
                if k == 0:
                    return a
                if name == "shl":
                    return d.mk("(%s & 4294967295)" % d.shl(A, k), [a])
                if name == "shr_u":
                    return d.mk(d.shr(A, k), [a])
                if name == "shr_s":
                    return d.mk("(%s & 4294967295)" % d.shr(d.s32(A), k), [a])
                if name == "rotr":
                    k = (32 - k) & 31
                return d.mk("((%s | %s) & 4294967295)" % (d.shl("(%s & %d)" % (A, M32 >> k), k), d.shr(A, 32 - k)), [a])
            K = "(%s & 31)" % B
            if name == "shl":
                return d.mk("(%s & 4294967295)" % d.shl(A, K), args)
            if name == "shr_u":
                return d.mk(d.shr(A, K), args)
            if name == "shr_s":
                return d.mk("(%s & 4294967295)" % d.shr(d.s32(A), K), args)
            if name == "rotr":
                K = "((32 - %s) & 31)" % B
            return d.mk("((%s | %s) & 4294967295)" % (d.shl(A, K), d.shr(A, "((32 - %s) & 31)" % K)), args)
        if name in ("div_u", "rem_u", "div_s", "rem_s"):
            if cb is None:
                self.guard(d.mk("(%s = 0)" % B, [b], isbool=True), "integer divide by zero")
            elif cb == 0:
                self.guard(d.const(1), "integer divide by zero")
                return d.const(0)
            if name == "div_u":
                return d.mk(d.idiv(A, B), args)
            if name == "rem_u":
                return d.mk(d.imod(A, B), args)
            SA = d.s32(A) if ca is None else str(to_s32(ca))
            SB = d.s32(B) if cb is None else "(%d)" % to_s32(cb)
            if name == "div_s":
                if cb is None or cb == 0xFFFFFFFF:
                    if ca is None:
                        cond = d.mk("(%s = 2147483648 AND %s = 4294967295)" % (A, B), args, isbool=True) if cb is None else d.mk("(%s = 2147483648)" % A, [a], isbool=True)
                        self.guard(cond, "integer overflow")
                    elif ca == 2147483648:
                        self.guard(d.mk("(%s = 4294967295)" % B, [b], isbool=True), "integer overflow")
                return d.mk("(%s & 4294967295)" % d.idiv(SA, SB), args)
            return d.mk("(%s & 4294967295)" % d.imod(SA, SB), args)
        cmpu = {"eq": "=", "ne": "<>", "lt_u": "<", "gt_u": ">", "le_u": "<=", "ge_u": ">="}
        if name in cmpu:
            return d.mk("(%s %s %s)" % (A, cmpu[name], B), args, isbool=True)
        cmps = {"lt_s": "<", "gt_s": ">", "le_s": "<=", "ge_s": ">="}
        if name in cmps:
            OA = "((%s + 2147483648) & 4294967295)" % A if ca is None else str((ca + 2147483648) & M32)
            OB = "((%s + 2147483648) & 4294967295)" % B if cb is None else str((cb + 2147483648) & M32)
            return d.mk("(%s %s %s)" % (OA, cmps[name], OB), args, isbool=True)
        raise CompileError("unsupported i32 op %s" % name)

    def unop32(self, name, a):
        d = self.d
        if a.const is not None:
            return d.const(fold32(name, a.const))
        A = d.ival(a)
        if name == "eqz":
            return d.mk("(%s = 0)" % A, [a], isbool=True)
        if name == "clz":
            return d.mk(d.i32_clz(A), [a])
        if name == "ctz":
            return d.mk(d.i32_ctz(A), [a])
        if name == "popcnt":
            return d.mk(d.i32_popcnt(A), [a])
        raise CompileError("unsupported i32 op %s" % name)

    def i32op(self, name):
        d = self.d
        if name in ("eqz", "clz", "ctz", "popcnt"):
            self.push(self.unop32(name, self.pop()))
            return None
        if name == "wrap_i64":
            a = self.pop()
            if a.const is not None:
                self.push(d.const(a.const & M32))
            else:
                self.push(d.mk("(%s & 4294967295)" % d.ival(a), [a]))
            return None
        if name in ("extend8_s", "extend16_s"):
            a = self.pop()
            bits = 8 if name == "extend8_s" else 16
            self.push(self.extend_load("i32", "x_s", a, bits // 8))
            return None
        b = self.pop()
        a = self.pop()
        self.push(self.binop32(name, a, b))
        return None

    def i64op(self, name):
        d = self.d
        if name in ("eqz", "clz", "ctz", "popcnt"):
            a = self.pop()
            if a.const is not None:
                self.push(d.const(fold64(name, a.const)))
                return None
            A = d.ival(a)
            if name == "eqz":
                self.push(d.mk("(%s = 0)" % A, [a], isbool=True))
            elif name == "clz":
                self.push(d.mk(d.i64_clz(A), [a]))
            elif name == "ctz":
                self.push(d.mk(d.i64_ctz(A), [a]))
            else:
                self.push(d.mk(d.i64_popcnt(A), [a]))
            return None
        if name in ("extend_i32_u",):
            return None
        if name == "extend_i32_s":
            a = self.pop()
            if a.const is not None:
                self.push(d.const(to_s32(a.const)))
            else:
                self.push(d.mk(d.s32(d.ival(a)), [a]))
            return None
        if name in ("extend8_s", "extend16_s", "extend32_s"):
            a = self.pop()
            nb = {"extend8_s": 1, "extend16_s": 2, "extend32_s": 4}[name]
            self.push(self.extend_load("i64", "x_s", a, nb))
            return None
        b = self.pop()
        a = self.pop()
        self.push(self.binop64(name, a, b))
        return None

    def binop64(self, name, a, b):
        d = self.d
        if a.const is not None and b.const is not None:
            try:
                return d.const(fold64(name, a.const, b.const))
            except Trap as t:
                self.guard(d.const(1), str(t))
                return d.const(0)
        A = d.ival(a)
        B = d.ival(b)
        args = [a, b]
        ca, cb = a.const, b.const
        if name == "add":
            if cb == 0:
                return a
            return d.mk(d.i64_add(A, B), args)
        if name == "sub":
            if cb == 0:
                return a
            return d.mk(d.i64_sub(A, B), args)
        if name == "mul":
            return d.mk(d.i64_mul(A, B), args)
        if name == "and":
            if cb == -1:
                return a
            return d.mk("(%s & %s)" % (A, B), args)
        if name == "or":
            if cb == 0:
                return a
            return d.mk("(%s | %s)" % (A, B), args)
        if name == "xor":
            if cb == 0:
                return a
            if cb == -1:
                return d.mk("(~%s)" % A, [a])
            return d.mk(d.xor(A, B), args)
        if name in ("shl", "shr_u", "shr_s", "rotl", "rotr"):
            if cb is not None:
                k = cb & 63
                if k == 0:
                    return a
                if name == "shl":
                    return d.mk(self.shl64c(A, k), [a])
                if name == "shr_s":
                    return d.mk(d.shr(A, k), [a])
                if name == "shr_u":
                    return d.mk("(%s & %d)" % (d.shr(A, k), (1 << (64 - k)) - 1), [a])
                if name == "rotr":
                    k = 64 - k
                return d.mk("(%s | (%s & %d))" % (self.shl64c(A, k), d.shr(A, 64 - k), (1 << k) - 1), [a])
            K = "(%s & 63)" % B
            if name == "shl":
                return d.mk(d.i64_shl(A, K), args)
            if name == "shr_s":
                return d.mk(d.shr(A, K), args)
            if name == "shr_u":
                return d.mk(self.shru64(A, K), args)
            if name == "rotr":
                K = "((64 - %s) & 63)" % K
            return d.mk("(CASE WHEN %s = 0 THEN %s ELSE (%s | %s) END)" % (K, A, d.i64_shl(A, K), self.shru64(A, "(64 - %s)" % K)), args)
        if name in ("div_u", "rem_u", "div_s", "rem_s"):
            if cb is None:
                self.guard(d.mk("(%s = 0)" % B, [b], isbool=True), "integer divide by zero")
            elif cb == 0:
                self.guard(d.const(1), "integer divide by zero")
                return d.const(0)
            if name in ("div_u", "rem_u"):
                return d.mk(d.i64_divrem_u(A, B, name == "rem_u"), args)
            if name == "div_s":
                if (cb is None or cb == -1) and (ca is None or ca == -(1 << 63)):
                    conds = []
                    if ca is None:
                        conds.append("%s = (-9223372036854775807-1)" % A)
                    if cb is None:
                        conds.append("%s = -1" % B)
                    if conds:
                        self.guard(d.mk("(%s)" % " AND ".join(conds), args, isbool=True), "integer overflow")
                    else:
                        self.guard(d.const(1), "integer overflow")
                if cb == -1:
                    return d.mk("(CASE WHEN %s = (-9223372036854775807-1) THEN %s ELSE 0 - %s END)" % (A, A, A), [a])
                return d.mk(d.idiv(A, B), args)
            if cb is not None:
                if cb == -1:
                    return d.const(0)
                return d.mk(d.imod(A, B), args)
            return d.mk("(CASE WHEN %s = -1 THEN 0 ELSE %s END)" % (B, d.imod(A, B)), args)
        cmps = {"eq": "=", "ne": "<>", "lt_s": "<", "gt_s": ">", "le_s": "<=", "ge_s": ">="}
        if name in cmps:
            return d.mk("(%s %s %s)" % (A, cmps[name], B), args, isbool=True)
        if name in ("lt_u", "gt_u", "le_u", "ge_u"):
            if name == "lt_u":
                return d.mk(d.i64_lt_u(A, B), args, isbool=True)
            if name == "gt_u":
                return d.mk(d.i64_lt_u(B, A), args, isbool=True)
            if name == "le_u":
                return d.mk("(NOT %s)" % d.i64_lt_u(B, A), args, isbool=True)
            return d.mk("(NOT %s)" % d.i64_lt_u(A, B), args, isbool=True)
        raise CompileError("unsupported i64 op %s" % name)

    def shl64c(self, A, k):
        d = self.d
        mask = (1 << (63 - k)) - 1
        top = "(%s & %d)" % (A, 1 << (63 - k))
        if d.name == "duckdb":
            low = "((%s & %d) * %d)" % (A, mask, 1 << k)
            return "(%s + CASE WHEN %s <> 0 THEN (-9223372036854775807-1) ELSE 0 END)" % (low, top)
        return "(%s << %d)" % (A, k)

    def shru64(self, A, K):
        d = self.d
        return "(CASE WHEN %s = 0 THEN %s ELSE (%s & %s) END)" % (K, A, d.shr(A, K), d.shr("9223372036854775807", "(%s - 1)" % K))

    def assemble(self):
        return self
