import struct

VALTYPES = {0x7F: "i32", 0x7E: "i64", 0x7D: "f32", 0x7C: "f64", 0x7B: "v128", 0x70: "funcref", 0x6F: "externref"}


class WasmError(Exception):
    pass


NUMERIC = {}
for i, n in enumerate("""i32.eqz i32.eq i32.ne i32.lt_s i32.lt_u i32.gt_s i32.gt_u i32.le_s i32.le_u i32.ge_s i32.ge_u
i64.eqz i64.eq i64.ne i64.lt_s i64.lt_u i64.gt_s i64.gt_u i64.le_s i64.le_u i64.ge_s i64.ge_u
f32.eq f32.ne f32.lt f32.gt f32.le f32.ge f64.eq f64.ne f64.lt f64.gt f64.le f64.ge
i32.clz i32.ctz i32.popcnt i32.add i32.sub i32.mul i32.div_s i32.div_u i32.rem_s i32.rem_u i32.and i32.or i32.xor i32.shl i32.shr_s i32.shr_u i32.rotl i32.rotr
i64.clz i64.ctz i64.popcnt i64.add i64.sub i64.mul i64.div_s i64.div_u i64.rem_s i64.rem_u i64.and i64.or i64.xor i64.shl i64.shr_s i64.shr_u i64.rotl i64.rotr
f32.abs f32.neg f32.ceil f32.floor f32.trunc f32.nearest f32.sqrt f32.add f32.sub f32.mul f32.div f32.min f32.max f32.copysign
f64.abs f64.neg f64.ceil f64.floor f64.trunc f64.nearest f64.sqrt f64.add f64.sub f64.mul f64.div f64.min f64.max f64.copysign
i32.wrap_i64 i32.trunc_f32_s i32.trunc_f32_u i32.trunc_f64_s i32.trunc_f64_u i64.extend_i32_s i64.extend_i32_u
i64.trunc_f32_s i64.trunc_f32_u i64.trunc_f64_s i64.trunc_f64_u f32.convert_i32_s f32.convert_i32_u f32.convert_i64_s
f32.convert_i64_u f32.demote_f64 f64.convert_i32_s f64.convert_i32_u f64.convert_i64_s f64.convert_i64_u f64.promote_f32
i32.reinterpret_f32 i64.reinterpret_f64 f32.reinterpret_i32 f64.reinterpret_i64
i32.extend8_s i32.extend16_s i64.extend8_s i64.extend16_s i64.extend32_s""".split()):
    NUMERIC[0x45 + i] = n

MEMOPS = {}
for i, n in enumerate("""i32.load i64.load f32.load f64.load i32.load8_s i32.load8_u i32.load16_s i32.load16_u
i64.load8_s i64.load8_u i64.load16_s i64.load16_u i64.load32_s i64.load32_u
i32.store i64.store f32.store f64.store i32.store8 i32.store16 i64.store8 i64.store16 i64.store32""".split()):
    MEMOPS[0x28 + i] = n

SIMPLE = {0x00: "unreachable", 0x01: "nop", 0x05: "else", 0x0B: "end", 0x0F: "return", 0x1A: "drop",
          0x1B: "select", 0xD1: "ref.is_null"}

FC_OPS = ["i32.trunc_sat_f32_s", "i32.trunc_sat_f32_u", "i32.trunc_sat_f64_s", "i32.trunc_sat_f64_u",
          "i64.trunc_sat_f32_s", "i64.trunc_sat_f32_u", "i64.trunc_sat_f64_s", "i64.trunc_sat_f64_u",
          "memory.init", "data.drop", "memory.copy", "memory.fill", "table.init", "elem.drop",
          "table.copy", "table.grow", "table.size", "table.fill"]


class Reader:
    def __init__(self, data, pos=0, end=None):
        self.data = data
        self.pos = pos
        self.end = len(data) if end is None else end

    def eof(self):
        return self.pos >= self.end

    def byte(self):
        if self.pos >= self.end:
            raise WasmError("unexpected end of data")
        b = self.data[self.pos]
        self.pos += 1
        return b

    def bytes(self, n):
        if self.pos + n > self.end:
            raise WasmError("unexpected end of data")
        b = self.data[self.pos:self.pos + n]
        self.pos += n
        return b

    def u(self):
        result = 0
        shift = 0
        while True:
            b = self.byte()
            result |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                return result

    def s(self, bits=64):
        result = 0
        shift = 0
        while True:
            b = self.byte()
            result |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                break
        if b & 0x40:
            result -= 1 << shift
        mask = (1 << bits) - 1
        result &= mask
        if result >> (bits - 1):
            result -= 1 << bits
        return result

    def name(self):
        return self.bytes(self.u()).decode("utf-8")

    def valtype(self):
        b = self.byte()
        if b not in VALTYPES:
            raise WasmError("unknown value type 0x%02x" % b)
        return VALTYPES[b]


class Func:
    def __init__(self, index, typeidx, params, results):
        self.index = index
        self.typeidx = typeidx
        self.params = params
        self.results = results
        self.locals = []
        self.body = None
        self.import_ = None
        self.name = None


class Module:
    def __init__(self):
        self.types = []
        self.funcs = []
        self.tables = []
        self.mems = []
        self.globals = []
        self.exports = {}
        self.start = None
        self.elems = []
        self.datas = []
        self.imported_globals = 0
        self.names = {}


def read_limits(r):
    flag = r.byte()
    lo = r.u()
    hi = r.u() if flag & 1 else None
    if flag & 4:
        raise WasmError("memory64 is not supported")
    return lo, hi


def eval_const(r, module):
    stack = []
    while True:
        op = r.byte()
        if op == 0x0B:
            break
        if op == 0x41:
            stack.append(("i32", r.s(32) & 0xFFFFFFFF))
        elif op == 0x42:
            stack.append(("i64", r.s(64)))
        elif op == 0x43:
            stack.append(("f32", struct.unpack("<I", r.bytes(4))[0]))
        elif op == 0x44:
            stack.append(("f64", struct.unpack("<q", r.bytes(8))[0]))
        elif op == 0x23:
            g = module.globals[r.u()]
            if g["init"] is None:
                raise WasmError("constant expression uses an imported global")
            stack.append((g["type"], g["init"]))
        elif op == 0xD0:
            r.byte()
            stack.append(("funcref", None))
        elif op == 0xD2:
            stack.append(("funcref", r.u()))
        elif op in (0x6A, 0x6B, 0x6C):
            b = stack.pop()[1]
            a = stack.pop()[1]
            v = a + b if op == 0x6A else a - b if op == 0x6B else a * b
            stack.append(("i32", v & 0xFFFFFFFF))
        elif op in (0x7C, 0x7D, 0x7E):
            b = stack.pop()[1]
            a = stack.pop()[1]
            v = a + b if op == 0x7C else a - b if op == 0x7D else a * b
            v &= (1 << 64) - 1
            if v >> 63:
                v -= 1 << 64
            stack.append(("i64", v))
        else:
            raise WasmError("unsupported constant expression opcode 0x%02x" % op)
    return stack[-1][1] if stack else None


def parse(data):
    if data[:4] != b"\0asm":
        raise WasmError("not a wasm binary")
    if struct.unpack("<I", data[4:8])[0] != 1:
        raise WasmError("unsupported wasm version")
    m = Module()
    r = Reader(data, 8)
    func_types = []
    while not r.eof():
        sid = r.byte()
        size = r.u()
        sr = Reader(data, r.pos, r.pos + size)
        r.pos += size
        if sid == 0:
            name = sr.name()
            if name == "name":
                try:
                    parse_names(sr, m)
                except WasmError:
                    pass
        elif sid == 1:
            for _ in range(sr.u()):
                form = sr.byte()
                if form != 0x60:
                    raise WasmError("unsupported type form 0x%02x" % form)
                params = [sr.valtype() for _ in range(sr.u())]
                results = [sr.valtype() for _ in range(sr.u())]
                m.types.append((params, results))
        elif sid == 2:
            for _ in range(sr.u()):
                mod = sr.name()
                nm = sr.name()
                kind = sr.byte()
                if kind == 0:
                    ti = sr.u()
                    f = Func(len(m.funcs), ti, *m.types[ti])
                    f.import_ = (mod, nm)
                    m.funcs.append(f)
                elif kind == 1:
                    sr.valtype()
                    m.tables.append({"limits": read_limits(sr), "elems": [], "import": (mod, nm)})
                elif kind == 2:
                    m.mems.append({"limits": read_limits(sr), "import": (mod, nm)})
                elif kind == 3:
                    t = sr.valtype()
                    mut = sr.byte()
                    m.globals.append({"type": t, "mut": bool(mut), "init": None, "import": (mod, nm)})
                    m.imported_globals += 1
                else:
                    raise WasmError("unsupported import kind %d" % kind)
        elif sid == 3:
            for _ in range(sr.u()):
                func_types.append(sr.u())
            for ti in func_types:
                m.funcs.append(Func(len(m.funcs), ti, *m.types[ti]))
        elif sid == 4:
            for _ in range(sr.u()):
                sr.valtype()
                m.tables.append({"limits": read_limits(sr), "elems": [], "import": None})
        elif sid == 5:
            for _ in range(sr.u()):
                m.mems.append({"limits": read_limits(sr), "import": None})
        elif sid == 6:
            for _ in range(sr.u()):
                t = sr.valtype()
                mut = sr.byte()
                init = eval_const(sr, m)
                m.globals.append({"type": t, "mut": bool(mut), "init": init, "import": None})
        elif sid == 7:
            for _ in range(sr.u()):
                nm = sr.name()
                kind = sr.byte()
                idx = sr.u()
                m.exports[nm] = (["func", "table", "memory", "global"][kind], idx)
        elif sid == 8:
            m.start = sr.u()
        elif sid == 9:
            for _ in range(sr.u()):
                parse_elem(sr, m)
        elif sid == 10:
            n = sr.u()
            first = len(m.funcs) - len(func_types)
            if n != len(func_types):
                raise WasmError("function and code section counts differ")
            for i in range(n):
                size = sr.u()
                end = sr.pos + size
                fr = Reader(data, sr.pos, end)
                locs = []
                for _ in range(fr.u()):
                    cnt = fr.u()
                    t = fr.valtype()
                    locs.extend([t] * cnt)
                f = m.funcs[first + i]
                f.locals = locs
                f.body = decode(data, fr.pos, end)
                sr.pos = end
        elif sid == 11:
            for _ in range(sr.u()):
                flag = sr.u()
                if flag == 1:
                    m.datas.append({"mode": "passive", "offset": None, "bytes": sr.bytes(sr.u())})
                else:
                    if flag == 2:
                        sr.u()
                    off = eval_const(sr, m)
                    m.datas.append({"mode": "active", "offset": off, "bytes": sr.bytes(sr.u())})
        elif sid == 12:
            pass
        else:
            raise WasmError("unknown section id %d" % sid)
    for nm, (kind, idx) in m.exports.items():
        if kind == "func" and m.funcs[idx].name is None:
            m.funcs[idx].name = nm
    for idx, nm in m.names.items():
        if idx < len(m.funcs):
            m.funcs[idx].name = nm
    return m


def parse_names(r, m):
    while not r.eof():
        sub = r.byte()
        size = r.u()
        end = r.pos + size
        if sub == 1:
            for _ in range(r.u()):
                idx = r.u()
                m.names[idx] = r.name()
        r.pos = end


def parse_elem(r, m):
    flag = r.u()
    table = 0
    offset = None
    exprs = flag & 4
    if flag & 1 == 0:
        if flag & 2:
            table = r.u()
        offset = eval_const(r, m)
        if flag & 2:
            r.byte()
    else:
        r.byte()
    items = []
    for _ in range(r.u()):
        if exprs:
            items.append(eval_const(r, m))
        else:
            items.append(r.u())
    m.elems.append({"table": table, "offset": offset, "items": items, "active": flag & 1 == 0})
    if flag & 1 == 0:
        t = m.tables[table]
        need = offset + len(items)
        while len(t["elems"]) < need:
            t["elems"].append(None)
        t["elems"][offset:need] = items


def blocktype(r):
    b = r.data[r.pos]
    if b == 0x40:
        r.pos += 1
        return ("empty",)
    if b in VALTYPES:
        r.pos += 1
        return ("val", VALTYPES[b])
    return ("type", r.s(33))


def decode(data, pos, end):
    r = Reader(data, pos, end)
    out = []
    while not r.eof():
        op = r.byte()
        if op in SIMPLE:
            out.append((SIMPLE[op],))
        elif op in NUMERIC:
            out.append((NUMERIC[op],))
        elif op in MEMOPS:
            align = r.u()
            if align & 0x40:
                r.u()
            out.append((MEMOPS[op], r.u()))
        elif op in (0x02, 0x03, 0x04):
            out.append(({2: "block", 3: "loop", 4: "if"}[op], blocktype(r)))
        elif op in (0x0C, 0x0D):
            out.append(("br" if op == 0x0C else "br_if", r.u()))
        elif op == 0x0E:
            labels = [r.u() for _ in range(r.u())]
            out.append(("br_table", labels, r.u()))
        elif op == 0x10:
            out.append(("call", r.u()))
        elif op == 0x11:
            ti = r.u()
            out.append(("call_indirect", ti, r.u()))
        elif op == 0x1C:
            n = r.u()
            for _ in range(n):
                r.valtype()
            out.append(("select",))
        elif 0x20 <= op <= 0x24:
            out.append((["local.get", "local.set", "local.tee", "global.get", "global.set"][op - 0x20], r.u()))
        elif op in (0x25, 0x26):
            out.append(("table.get" if op == 0x25 else "table.set", r.u()))
        elif op in (0x3F, 0x40):
            r.u()
            out.append(("memory.size" if op == 0x3F else "memory.grow",))
        elif op == 0x41:
            out.append(("i32.const", r.s(32) & 0xFFFFFFFF))
        elif op == 0x42:
            out.append(("i64.const", r.s(64)))
        elif op == 0x43:
            out.append(("f32.const", struct.unpack("<I", r.bytes(4))[0]))
        elif op == 0x44:
            out.append(("f64.const", struct.unpack("<q", r.bytes(8))[0]))
        elif op == 0xD0:
            r.byte()
            out.append(("ref.null",))
        elif op == 0xD2:
            out.append(("ref.func", r.u()))
        elif op == 0xFC:
            sub = r.u()
            if sub >= len(FC_OPS):
                raise WasmError("unknown 0xfc opcode %d" % sub)
            name = FC_OPS[sub]
            if name == "memory.init":
                d = r.u()
                r.u()
                out.append((name, d))
            elif name in ("data.drop", "elem.drop", "table.grow", "table.size", "table.fill"):
                out.append((name, r.u()))
            elif name == "memory.copy":
                r.u()
                r.u()
                out.append((name,))
            elif name == "memory.fill":
                r.u()
                out.append((name,))
            elif name in ("table.init", "table.copy"):
                a = r.u()
                b = r.u()
                out.append((name, a, b))
            else:
                out.append((name,))
        elif op == 0xFD:
            raise WasmError("SIMD instructions are not supported")
        else:
            raise WasmError("unknown opcode 0x%02x" % op)
    return out
