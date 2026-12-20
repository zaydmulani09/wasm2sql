from .sqlgen import M32, M64, to_s32, to_s64


class Trap(Exception):
    pass


def clz(v, w):
    return w - v.bit_length()


def ctz(v, w):
    if v == 0:
        return w
    return (v & -v).bit_length() - 1


def tdiv(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def trem(a, b):
    return a - b * tdiv(a, b)


def fold32(op, a, b=None):
    s = to_s32
    if op == "eqz":
        return int(a == 0)
    if op == "clz":
        return clz(a, 32)
    if op == "ctz":
        return ctz(a, 32)
    if op == "popcnt":
        return bin(a).count("1")
    if op == "add":
        return (a + b) & M32
    if op == "sub":
        return (a - b) & M32
    if op == "mul":
        return (a * b) & M32
    if op in ("div_s", "div_u", "rem_s", "rem_u"):
        if b == 0:
            raise Trap("integer divide by zero")
        if op == "div_u":
            return a // b
        if op == "rem_u":
            return a % b
        if op == "div_s":
            if s(a) == -(1 << 31) and s(b) == -1:
                raise Trap("integer overflow")
            return tdiv(s(a), s(b)) & M32
        return trem(s(a), s(b)) & M32
    if op == "and":
        return a & b
    if op == "or":
        return a | b
    if op == "xor":
        return a ^ b
    if op == "shl":
        return (a << (b & 31)) & M32
    if op == "shr_u":
        return a >> (b & 31)
    if op == "shr_s":
        return (s(a) >> (b & 31)) & M32
    if op == "rotl":
        k = b & 31
        return ((a << k) | (a >> ((32 - k) & 31))) & M32 if k else a
    if op == "rotr":
        k = b & 31
        return ((a >> k) | (a << ((32 - k) & 31))) & M32 if k else a
    cmp = {"eq": a == b, "ne": a != b, "lt_u": a < b, "gt_u": a > b, "le_u": a <= b, "ge_u": a >= b}
    if op in cmp:
        return int(cmp[op])
    if b is not None:
        sa, sb = s(a), s(b)
        cmp = {"lt_s": sa < sb, "gt_s": sa > sb, "le_s": sa <= sb, "ge_s": sa >= sb}
        if op in cmp:
            return int(cmp[op])
    raise KeyError(op)


def fold64(op, a, b=None):
    u = lambda x: x & M64
    s = to_s64
    if op == "eqz":
        return int(a == 0)
    if op == "clz":
        return clz(u(a), 64)
    if op == "ctz":
        return ctz(u(a), 64)
    if op == "popcnt":
        return bin(u(a)).count("1")
    if op == "add":
        return s(a + b)
    if op == "sub":
        return s(a - b)
    if op == "mul":
        return s(a * b)
    if op in ("div_s", "div_u", "rem_s", "rem_u"):
        if b == 0:
            raise Trap("integer divide by zero")
        if op == "div_u":
            return s(u(a) // u(b))
        if op == "rem_u":
            return s(u(a) % u(b))
        if op == "div_s":
            if a == -(1 << 63) and b == -1:
                raise Trap("integer overflow")
            return s(tdiv(a, b))
        return s(trem(a, b))
    if op == "and":
        return s(a & b)
    if op == "or":
        return s(a | b)
    if op == "xor":
        return s(a ^ b)
    if op == "shl":
        return s(a << (b & 63))
    if op == "shr_u":
        return s(u(a) >> (b & 63))
    if op == "shr_s":
        return a >> (b & 63)
    if op == "rotl":
        k = b & 63
        return s((u(a) << k) | (u(a) >> ((64 - k) & 63))) if k else a
    if op == "rotr":
        k = b & 63
        return s((u(a) >> k) | (u(a) << ((64 - k) & 63))) if k else a
    cmp = {"eq": a == b, "ne": a != b, "lt_s": a < b, "gt_s": a > b, "le_s": a <= b, "ge_s": a >= b}
    if op in cmp:
        return int(cmp[op])
    ua, ub = u(a), u(b)
    cmp = {"lt_u": ua < ub, "gt_u": ua > ub, "le_u": ua <= ub, "ge_u": ua >= ub}
    return int(cmp[op])
