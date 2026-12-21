import re

M32 = 4294967295
TOK = re.compile(r"\(|\)|\bCASE\b|\bEND\b")


def nest(s):
    d = m = 0
    for t in TOK.findall(s):
        if t == "(" or t == "CASE":
            d += 1
            if d > m:
                m = d
        else:
            d -= 1
    return m
M64 = (1 << 64) - 1
I64MIN = -(1 << 63)
I64MAX = (1 << 63) - 1


def to_s64(v):
    v &= M64
    return v - (1 << 64) if v >> 63 else v


def to_s32(v):
    v &= M32
    return v - (1 << 32) if v >> 31 else v


class V:
    __slots__ = ("sql", "isbool", "const", "col", "depth", "heavy", "blob", "pd")

    def __init__(self, sql, isbool=False, const=None, col=None, depth=0, heavy=0, blob=False, pd=None):
        self.sql = sql
        self.pd = nest(sql) if pd is None else pd
        self.isbool = isbool
        self.const = const
        self.col = col
        self.depth = depth
        self.heavy = heavy
        self.blob = blob

    def __repr__(self):
        return "V(%s)" % self.sql


def lit(d, v):
    if v == I64MIN:
        return "(-9223372036854775807-1)"
    s = "(%d)" % v if v < 0 else str(v)
    if d.name != "sqlite" and -2147483648 <= v <= 2147483647:
        return s + d.int8
    return s


class Dialect:
    name = None

    def __init__(self):
        self.memo = {}

    def const(self, v):
        s = lit(self, v)
        return V(s, const=v, pd=1 if s[0] == "(" else 0)

    def col(self, name, blob=False):
        return V(name, col=name, blob=blob, pd=0)

    def mk(self, sql, args, isbool=False, heavy=0, blob=False):
        depth = 1 + max([a.depth for a in args], default=0)
        h = heavy + sum(a.heavy for a in args)
        res = sql
        top = 0
        for a in sorted(args, key=lambda a: -len(a.sql)):
            if a.pd > 1:
                res = res.replace(a.sql, "@")
                if a.pd > top:
                    top = a.pd
        return V(sql, isbool=isbool, depth=depth, heavy=h, blob=blob, pd=nest(res) + top)

    def ival(self, v):
        if v.isbool:
            return self.b2i(v.sql)
        return v.sql

    def bval(self, v):
        if v.isbool:
            return v.sql
        if v.const is not None:
            return self.true() if v.const else self.false()
        return "(%s <> 0)" % v.sql

    def true(self):
        return "(1 = 1)"

    def false(self):
        return "(1 = 0)"

    def b2i(self, s):
        return "CAST(%s AS BIGINT)" % s

    def shl(self, a, k):
        return "(%s << %s)" % (a, k)

    def shr(self, a, k):
        return "(%s >> %s)" % (a, k)

    def idiv(self, a, b):
        return "(%s / %s)" % (a, b)

    def imod(self, a, b):
        return "(%s %% %s)" % (a, b)

    def xor(self, a, b):
        return "(%s # %s)" % (a, b)

    def gt0max(self, a, b):
        return "greatest(%s, %s)" % (a, b)

    def s32(self, a):
        return "(((%s + 2147483648) & 4294967295) - 2147483648)" % a

    def u32(self, x):
        return "(%s & 4294967295)" % x

    def i32_mul(self, a, b, ca, cb):
        if cb is not None and cb < (1 << 31):
            return "((%s * %d) & 4294967295)" % (a, cb)
        if ca is not None and ca < (1 << 31):
            return "((%s * %d) & 4294967295)" % (b, ca)
        if cb is not None:
            return "((%s * %d + (((%s * %d) & 65535) << 16)) & 4294967295)" % (a, cb & 65535, a, cb >> 16)
        return "((%s * (%s & 65535) + (((%s * (%s >> 16)) & 65535) << 16)) & 4294967295)" % (a, b, a, b)

    def bits32(self, a):
        raise NotImplementedError

    def i32_clz(self, a):
        return "(32 - length(ltrim(%s, '0')))" % self.bitstr(a, 32)

    def i32_ctz(self, a):
        return "(32 - length(rtrim(%s, '0')))" % self.bitstr(a, 32)

    def i64_clz(self, a):
        return "(64 - length(ltrim(%s, '0')))" % self.bitstr(a, 64)

    def i64_ctz(self, a):
        return "(64 - length(rtrim(%s, '0')))" % self.bitstr(a, 64)

    def wrap64(self, x):
        raise NotImplementedError

    def i64_add(self, a, b):
        lo = "((%s & 4294967295) + (%s & 4294967295))" % (a, b)
        hi = "((%s >> 32) + (%s >> 32) + (%s >> 32))" % (a, b, lo)
        return self.join64(hi, lo)

    def i64_sub(self, a, b):
        lo = "((%s & 4294967295) - (%s & 4294967295))" % (a, b)
        hi = "((%s >> 32) - (%s >> 32) + (%s >> 32))" % (a, b, lo)
        return self.join64(hi, lo)

    def join64(self, hi, lo):
        return "((%s << 32) | (%s & 4294967295))" % (hi, lo)

    def i64_shl(self, a, k):
        return "(%s << %s)" % (a, k)

    def trap(self, msg):
        raise NotImplementedError

    def hexbytes(self, v, n):
        return "unhex(printf('%%0%dX', %s))" % (2 * n, v)


class SQLite(Dialect):
    name = "sqlite"

    def b2i(self, s):
        return s

    def bval(self, v):
        if v.isbool:
            return v.sql
        if v.const is not None:
            return "1" if v.const else "0"
        return v.sql

    def true(self):
        return "1"

    def false(self):
        return "0"

    def xor(self, a, b):
        return "((%s | %s) - (%s & %s))" % (a, b, a, b)

    def gt0max(self, a, b):
        return "max(%s, %s)" % (a, b)

    def i32_clz(self, a):
        return "(32 - (%s))" % " + ".join("(%s >= %d)" % (a, 1 << k) for k in range(32))

    def i32_ctz(self, a):
        return "(%s)" % " + ".join("((%s & %d) = 0)" % (a, (1 << (k + 1)) - 1) for k in range(32))

    def i64_clz(self, a):
        return "(CASE WHEN %s < 0 THEN 0 ELSE 64 - (%s) END)" % (a, " + ".join("(%s >= %d)" % (a, 1 << k) for k in range(63)))

    def i64_ctz(self, a):
        masks = [(1 << (k + 1)) - 1 for k in range(63)] + [-1]
        return "(%s)" % " + ".join("((%s & %s) = 0)" % (a, m if m >= 0 else "(-1)") for m in masks)

    def popcnt(self, a, nib):
        return "(%s)" % " + ".join("substr('0112122312232334', ((%s >> %d) & 15) + 1, 1)" % (a, 4 * k) for k in range(nib))

    def i32_popcnt(self, a):
        return self.popcnt(a, 8)

    def i64_popcnt(self, a):
        return self.popcnt(a, 16)

    def i64_mul(self, a, b):
        al = "(%s & 4294967295)" % a
        ah = "(%s >> 32)" % a
        bl = "(%s & 4294967295)" % b
        bh = "(%s >> 32)" % b
        p0 = "(%s * (%s & 65535))" % (al, bl)
        p1 = "(%s * (%s >> 16))" % (al, bl)
        low = "(%s + ((%s & 65535) << 16))" % (p0, p1)
        carry = "((%s >> 32) + (%s >> 16))" % (low, p1)
        hi = "(%s + ((%s * %s) & 4294967295) + ((%s * %s) & 4294967295))" % (carry, ah, bl, al, bh)
        return "((%s << 32) | (%s & 4294967295))" % (hi, low)

    def i64_lt_u(self, a, b):
        return "((%s < %s) <> ((%s < 0) <> (%s < 0)))" % (a, b, a, b)

    def i64_divrem_u(self, a, b, rem):
        mx = "9223372036854775807"
        qh = "(%s / %s)" % (mx, b)
        rh = "((%s %% %s) + 1)" % (mx, b)
        ap = "(%s & %s)" % (a, mx)
        qa = "(%s / %s)" % (ap, b)
        ra = "(%s %% %s)" % (ap, b)
        c = "(%s >= %s - %s)" % (ra, b, rh)
        ult = self.i64_lt_u(a, b)
        if not rem:
            neg_b = "(CASE WHEN %s THEN 0 ELSE 1 END)" % ult
            big = "(CASE WHEN %s = 1 THEN %s ELSE %s + %s + %s END)" % (b, a, qh, qa, c)
            return "(CASE WHEN %s < 0 THEN %s WHEN %s >= 0 THEN %s / %s ELSE %s END)" % (b, neg_b, a, a, b, big)
        neg_b = "(CASE WHEN %s THEN %s ELSE %s - %s END)" % (ult, a, a, b)
        big = "(CASE WHEN %s = 1 THEN 0 WHEN %s THEN %s - (%s - %s) ELSE %s + %s END)" % (b, c, ra, b, rh, ra, rh)
        return "(CASE WHEN %s < 0 THEN %s WHEN %s >= 0 THEN %s %% %s ELSE %s END)" % (b, neg_b, a, a, b, big)

    def trap(self, msg):
        return "json_extract('{}', 'wasm trap: %s' || substr(n, 1, 0))" % msg

    def load(self, m, ml, ea, n):
        if n == 8:
            hi = "json_extract('0x0' || hex(substr(%s, -(%s + 8), 4)), '$')" % (m, ea)
            lo = "json_extract('0x0' || hex(substr(%s, -(%s + 4), 4)), '$')" % (m, ea)
            return "((%s << 32) | %s)" % (hi, lo)
        return "json_extract('0x0' || hex(substr(%s, -(%s + %d), %d)), '$')" % (m, ea, n, n)

    def store(self, m, mcol, ml, ea, n, byts):
        if mcol:
            x = m
        else:
            x = "x"
        body = "CAST(substr(%s, 1, %s - %s - %s) || %s || zeroblob(%s - %s) || substr(%s, -(%s), %s) AS BLOB)" % (
            x, ml, ea, n, byts, ea, ml, x, ea, ea)
        if mcol:
            return body
        return "(SELECT %s FROM (SELECT %s AS x))" % (body, m)

    def fill(self, m, mcol, ml, ea, nexpr, val):
        byts = "unhex(replace(hex(zeroblob(%s)), '00', printf('%%02X', %s)))" % (nexpr, val)
        return self.store(m, mcol, ml, ea, nexpr, byts)

    def readrange(self, m, ml, ea, nexpr):
        return "CAST(zeroblob(%s - max(min(%s - %s, %s), 0)) || substr(%s, -(%s + %s), %s) AS BLOB)" % (
            nexpr, ml, ea, nexpr, m, ea, nexpr, nexpr)

    def cat(self, a, b):
        return "CAST(%s || %s AS BLOB)" % (a, b)

    def blob_lit(self, b):
        return "X'%s'" % b.hex().upper()

    def zeros(self, n):
        return "zeroblob(%s)" % n

    def blob_len(self, b):
        return "length(%s)" % b

    def cs_init(self):
        return "'[-1]'"

    def cs_push(self, cs, vals):
        return "json_insert(%s, %s)" % (cs, ", ".join("'$[#]', %s" % v for v in vals))

    def cs_get(self, cs, back):
        return "(%s ->> '$[#-%d]')" % (cs, back + 1)

    def cs_pop(self, cs, k):
        return "json_remove(%s, %s)" % (cs, ", ".join(["'$[#-1]'"] * k))

    def cs_len(self, cs):
        return "json_array_length(%s)" % cs

    def cs_at(self, cs, i):
        return "(%s ->> ('$[' || (%s) || ']'))" % (cs, i)

    def cs_trunc(self, cs, k):
        return "(SELECT json_group_array(value) FROM json_each(%s) WHERE key < (%s))" % (cs, k)


class Postgres(Dialect):
    name = "postgres"
    int8 = "::int8"

    def b2i(self, s):
        return "(%s)::int::int8" % s

    def shl(self, a, k):
        return "(%s << (%s)::int)" % (a, k)

    def shr(self, a, k):
        return "(%s >> (%s)::int)" % (a, k)

    def i64_shl(self, a, k):
        return "(%s << (%s)::int)" % (a, k)

    def join64(self, hi, lo):
        return "((%s << 32) | (%s & 4294967295))" % (hi, lo)

    def idiv(self, a, b):
        return "(%s / nullif(%s, 0))" % (a, b)

    def imod(self, a, b):
        return "(%s %% nullif(%s, 0))" % (a, b)

    def bitstr(self, a, n):
        return "(%s)::bit(%d)::text" % (a, n)

    def i32_clz(self, a):
        return "(32 - length(ltrim(%s, '0')))::int8" % self.bitstr(a, 32)

    def i32_ctz(self, a):
        return "(32 - length(rtrim(%s, '0')))::int8" % self.bitstr(a, 32)

    def i64_clz(self, a):
        return "(64 - length(ltrim(%s, '0')))::int8" % self.bitstr(a, 64)

    def i64_ctz(self, a):
        return "(64 - length(rtrim(%s, '0')))::int8" % self.bitstr(a, 64)

    def i32_popcnt(self, a):
        return "bit_count((%s)::bit(32))" % a

    def i64_popcnt(self, a):
        return "bit_count((%s)::bit(64))" % a

    def num_wrap(self, x):
        return "(((%s %% 18446744073709551616) + 27670116110564327424) %% 18446744073709551616 - 9223372036854775808)::int8" % x

    def i64_mul(self, a, b):
        return self.num_wrap("((%s)::numeric * %s)" % (a, b))

    def i64_lt_u(self, a, b):
        return "((%s # (-9223372036854775807-1)) < (%s # (-9223372036854775807-1)))" % (a, b)

    def u64n(self, a):
        return "(((%s)::numeric + 18446744073709551616) %% 18446744073709551616)" % a

    def i64_divrem_u(self, a, b, rem):
        if rem:
            return self.num_wrap("mod(%s, %s)" % (self.u64n(a), self.u64n(b)))
        return self.num_wrap("div(%s, %s)" % (self.u64n(a), self.u64n(b)))

    def trap(self, msg):
        return "CAST('wasm trap: %s' || substr(n::text, 1, 0) AS int8)" % msg

    def load(self, m, ml, ea, n):
        return "('x' || lpad(encode(substring(%s from (%s - %s - %d)::int for %d), 'hex'), %d, '0'))::bit(%d)::int8" % (
            m, ml, ea, n - 1, n, 2 * n, 8 * n)

    def hexbytes(self, v, n):
        return "decode(lpad(to_hex(%s), %d, '0'), 'hex')" % (v, 2 * n)

    def store(self, m, mcol, ml, ea, n, byts):
        return "overlay(decode(repeat('00', greatest(%s + %s - %s, 0)::int), 'hex') || %s placing %s from (greatest(%s, %s + %s) - %s - %s + 1)::int for (%s)::int)" % (
            ea, n, ml, m, byts, ml, ea, n, ea, n, n)

    def fill(self, m, mcol, ml, ea, nexpr, val):
        byts = "decode(repeat(lpad(to_hex(%s), 2, '0'), (%s)::int), 'hex')" % (val, nexpr)
        return self.store(m, mcol, ml, ea, nexpr, byts)

    def readrange(self, m, ml, ea, nexpr):
        return "(decode(repeat('00', (%s - greatest(least(%s - %s, %s), 0))::int), 'hex') || substring(%s from (%s - %s - %s + 1)::int for (%s)::int))" % (
            nexpr, ml, ea, nexpr, m, ml, ea, nexpr, nexpr)

    def cat(self, a, b):
        return "(%s || %s)" % (a, b)

    def blob_lit(self, b):
        return "'\\x%s'::bytea" % b.hex()

    def zeros(self, n):
        return "decode(repeat('00', (%s)::int), 'hex')" % n

    def blob_len(self, b):
        return "length(%s)" % b

    def cs_init(self):
        return "ARRAY[-1]::int8[]"

    def cs_push(self, cs, vals):
        return "(%s || ARRAY[%s]::int8[])" % (cs, ", ".join(vals))

    def cs_get(self, cs, back):
        return "(%s)[cardinality(%s) - %d]" % (cs, cs, back)

    def cs_pop(self, cs, k):
        return "(%s)[1:cardinality(%s) - %d]" % (cs, cs, k)

    def cs_len(self, cs):
        return "cardinality(%s)" % cs

    def cs_at(self, cs, i):
        return "(%s)[(%s) + 1]" % (cs, i)

    def cs_trunc(self, cs, k):
        return "(%s)[1:(%s)]" % (cs, k)


class DuckDB(Dialect):
    name = "duckdb"
    int8 = "::BIGINT"

    def xor(self, a, b):
        return "xor(%s, %s)" % (a, b)

    def idiv(self, a, b):
        return "(%s // nullif(%s, 0))" % (a, b)

    def imod(self, a, b):
        return "(%s %% nullif(%s, 0))" % (a, b)

    def bitstr(self, a, n):
        if n == 32:
            return "CAST(CAST(CAST(%s AS UINTEGER) AS BIT) AS VARCHAR)" % a
        return "CAST(CAST(%s AS BIT) AS VARCHAR)" % a

    def i32_popcnt(self, a):
        return "CAST(bit_count(%s) AS BIGINT)" % a

    def i64_popcnt(self, a):
        return "CAST(bit_count(%s) AS BIGINT)" % a

    def hwrap(self, x):
        return "CAST((((%s) + 9223372036854775808) & 18446744073709551615) - 9223372036854775808 AS BIGINT)" % x

    def hu(self, a):
        return "(CAST(%s AS HUGEINT) & 18446744073709551615)" % a

    def i64_add(self, a, b):
        return self.hwrap("CAST(%s AS HUGEINT) + %s" % (a, b))

    def i64_sub(self, a, b):
        return self.hwrap("CAST(%s AS HUGEINT) - %s" % (a, b))

    def i64_mul(self, a, b):
        return self.hwrap("(CAST(%s AS HUGEINT) * %s)" % (a, b))

    def i32_mul(self, a, b, ca, cb):
        if cb is not None and cb < (1 << 31):
            return "((%s * %d) & 4294967295)" % (a, cb)
        if ca is not None and ca < (1 << 31):
            return "((%s * %d) & 4294967295)" % (b, ca)
        return "CAST((CAST(%s AS UBIGINT) * CAST(%s AS UBIGINT)) %% 4294967296 AS BIGINT)" % (a, b)

    def i64_shl(self, a, k):
        return self.hwrap("(%s << CAST(%s AS INTEGER))" % (self.hu(a), k))

    def i64_lt_u(self, a, b):
        return "(%s < %s)" % (self.hu(a), self.hu(b))

    def i64_divrem_u(self, a, b, rem):
        if rem:
            return self.hwrap("(%s %% %s)" % (self.hu(a), self.hu(b)))
        return self.hwrap("(%s // %s)" % (self.hu(a), self.hu(b)))

    def trap(self, msg):
        return "CAST(error('wasm trap: %s' || substr(CAST(n AS VARCHAR), 1, 0)) AS BIGINT)" % msg

    def load(self, m, ml, ea, n):
        s = "%s[greatest(%s - %s - %d, 1):greatest(%s - %s, 0)]" % (m, ml, ea, n - 1, ml, ea)
        if n == 8:
            return self.hwrap("CAST(CAST('0x0' || hex(%s) AS UBIGINT) AS HUGEINT)" % s)
        return "CAST('0x0' || hex(%s) AS BIGINT)" % s

    def store(self, m, mcol, ml, ea, n, byts):
        x = m if mcol else "x"
        body = "(%s[1:greatest(%s - %s - %s, 0)] || %s || repeat('\\x00'::BLOB, greatest(%s - %s, 0)) || %s[greatest(%s - %s + 1, 1):])" % (
            x, ml, ea, n, byts, ea, ml, x, ml, ea)
        if mcol:
            return body
        return "list_transform([%s], lambda x: %s)[1]" % (m, body)

    def fill(self, m, mcol, ml, ea, nexpr, val):
        byts = "repeat(unhex(printf('%%02X', %s)), CAST(%s AS BIGINT))" % (val, nexpr)
        return self.store(m, mcol, ml, ea, nexpr, byts)

    def readrange(self, m, ml, ea, nexpr):
        return "(repeat('\\x00'::BLOB, %s - greatest(least(%s - %s, %s), 0)) || %s[greatest(%s - %s - %s + 1, 1):greatest(%s - %s, 0)])" % (
            nexpr, ml, ea, nexpr, m, ml, ea, nexpr, ml, ea)

    def cat(self, a, b):
        return "(%s || %s)" % (a, b)

    def blob_lit(self, b):
        if not b:
            return "''::BLOB"
        return "unhex('%s')" % b.hex().upper()

    def zeros(self, n):
        return "repeat('\\x00'::BLOB, %s)" % n

    def blob_len(self, b):
        return "octet_length(%s)" % b

    def cs_init(self):
        return "[-1]::BIGINT[]"

    def cs_push(self, cs, vals):
        return "list_concat(%s, [%s])" % (cs, ", ".join("CAST(%s AS BIGINT)" % v for v in vals))

    def cs_get(self, cs, back):
        return "(%s)[-%d]" % (cs, back + 1)

    def cs_pop(self, cs, k):
        return "(%s)[1:-%d]" % (cs, k + 1)

    def cs_len(self, cs):
        return "len(%s)" % cs

    def cs_at(self, cs, i):
        return "(%s)[(%s) + 1]" % (cs, i)

    def cs_trunc(self, cs, k):
        return "(%s)[1:(%s)]" % (cs, k)


DIALECTS = {"sqlite": SQLite, "postgres": Postgres, "duckdb": DuckDB}
