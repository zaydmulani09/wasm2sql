import random

I32_LOCALS = ["$a", "$b"] + ["$l%d" % i for i in range(6)]
I64_LOCALS = ["$c", "$d"] + ["$q%d" % i for i in range(4)]
BIN32 = ["add", "sub", "mul", "and", "or", "xor", "shl", "shr_s", "shr_u", "rotl", "rotr"]
BIN64 = BIN32
DIV = ["div_s", "div_u", "rem_s", "rem_u"]
CMP = ["eq", "ne", "lt_s", "lt_u", "gt_s", "gt_u", "le_s", "le_u", "ge_s", "ge_u"]
UN32 = ["clz", "ctz", "popcnt", "extend8_s", "extend16_s"]
UN64 = ["clz", "ctz", "popcnt", "extend8_s", "extend16_s", "extend32_s"]


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)

    def addr(self):
        return "(i32.and %s (i32.const 1020))" % self.e32(1)

    def e32(self, depth):
        r = self.r
        k = r.random()
        if depth <= 0 or k < 0.25:
            if r.random() < 0.7:
                return "(local.get %s)" % r.choice(I32_LOCALS)
            return "(i32.const %d)" % r.choice([0, 1, 5, 31, 255, -1, -2147483648, 2147483647, r.getrandbits(32) - (1 << 31)])
        if k < 0.55:
            return "(i32.%s %s %s)" % (r.choice(BIN32), self.e32(depth - 1), self.e32(depth - 1))
        if k < 0.62:
            return "(i32.%s %s (i32.or %s (i32.const 1)))" % (r.choice(DIV), self.e32(depth - 1), self.e32(depth - 1))
        if k < 0.70:
            return "(i32.%s %s %s)" % (r.choice(CMP), self.e32(depth - 1), self.e32(depth - 1))
        if k < 0.76:
            return "(i64.%s %s %s)" % (r.choice(CMP), self.e64(depth - 1), self.e64(depth - 1))
        if k < 0.82:
            return "(i32.%s %s)" % (r.choice(UN32 + ["eqz"]), self.e32(depth - 1))
        if k < 0.86:
            return "(i32.wrap_i64 %s)" % self.e64(depth - 1)
        if k < 0.93:
            op = r.choice(["i32.load", "i32.load8_s", "i32.load8_u", "i32.load16_s", "i32.load16_u"])
            return "(%s offset=%d %s)" % (op, r.choice([0, 1, 4, 8, 100]), self.addr())
        if k < 0.97:
            return "(select %s %s %s)" % (self.e32(depth - 1), self.e32(depth - 1), self.e32(depth - 1))
        return "(call $h1 %s %s)" % (self.e32(depth - 1), self.e32(depth - 1))

    def e64(self, depth):
        r = self.r
        k = r.random()
        if depth <= 0 or k < 0.25:
            if r.random() < 0.7:
                return "(local.get %s)" % r.choice(I64_LOCALS)
            return "(i64.const %d)" % r.choice([0, 1, 63, -1, -(1 << 63), (1 << 63) - 1, r.getrandbits(64) - (1 << 63)])
        if k < 0.55:
            return "(i64.%s %s %s)" % (r.choice(BIN64), self.e64(depth - 1), self.e64(depth - 1))
        if k < 0.62:
            return "(i64.%s %s (i64.or %s (i64.const 1)))" % (r.choice(DIV), self.e64(depth - 1), self.e64(depth - 1))
        if k < 0.70:
            return "(i64.%s %s)" % (r.choice(UN64), self.e64(depth - 1))
        if k < 0.80:
            return "(i64.extend_i32_%s %s)" % (r.choice("su"), self.e32(depth - 1))
        if k < 0.90:
            op = r.choice(["i64.load", "i64.load8_s", "i64.load16_u", "i64.load32_s", "i64.load32_u"])
            return "(%s offset=%d %s)" % (op, r.choice([0, 2, 3, 16]), self.addr())
        if k < 0.95:
            return "(select %s %s %s)" % (self.e64(depth - 1), self.e64(depth - 1), self.e32(depth - 1))
        return "(call $h2 %s %s)" % (self.e64(depth - 1), self.e32(depth - 1))

    def stmt(self, depth, loopvar=None):
        r = self.r
        k = r.random()
        if k < 0.35:
            return "(local.set %s %s)" % (r.choice(I32_LOCALS), self.e32(3))
        if k < 0.55:
            return "(local.set %s %s)" % (r.choice(I64_LOCALS), self.e64(3))
        if k < 0.65:
            op = r.choice(["i32.store", "i32.store8", "i32.store16"])
            return "(%s offset=%d %s %s)" % (op, r.choice([0, 1, 4, 8]), self.addr(), self.e32(2))
        if k < 0.72:
            op = r.choice(["i64.store", "i64.store8", "i64.store32"])
            return "(%s offset=%d %s %s)" % (op, r.choice([0, 3, 16]), self.addr(), self.e64(2))
        if depth <= 0:
            return "(local.set %s %s)" % (r.choice(I32_LOCALS), self.e32(2))
        if k < 0.82:
            return "(if %s (then %s) (else %s))" % (self.e32(2), self.block(depth - 1, 3), self.block(depth - 1, 2))
        if k < 0.90:
            v = "$i%d" % depth
            body = self.block(depth - 1, 4)
            return ("(local.set %s (i32.const 0)) (block $B%d (loop $L%d (br_if $B%d (i32.ge_u (local.get %s) (i32.const %d))) %s "
                    "(br_if $B%d %s) (local.set %s (i32.add (local.get %s) (i32.const 1))) (br $L%d)))") % (
                v, depth, depth, depth, v, r.randint(1, 6), body, depth, "(i32.eq (local.get $l0) (i32.const 77))", v, v, depth)
        if k < 0.95:
            return "(block $X%d %s (br_if $X%d %s) %s)" % (depth, self.block(depth - 1, 2), depth, self.e32(2), self.block(depth - 1, 2))
        return "(memory.fill (i32.add (i32.const 1100) (i32.and %s (i32.const 63))) %s (i32.and %s (i32.const 31)))" % (
            self.e32(1), self.e32(1), self.e32(1))

    def block(self, depth, n):
        return " ".join(self.stmt(depth) for _ in range(self.r.randint(1, n)))


def program(seed):
    g = Gen(seed)
    body = g.block(3, 14)
    locs = " ".join("(local $l%d i32)" % i for i in range(6)) + " " + " ".join("(local $q%d i64)" % i for i in range(4))
    locs += " (local $i1 i32) (local $i2 i32) (local $i3 i32)"
    fold = "(local.get $c)"
    for v in I64_LOCALS[1:]:
        fold = "(i64.add (i64.mul %s (i64.const 1000003)) (local.get %s))" % (fold, v)
    for v in I32_LOCALS:
        fold = "(i64.add (i64.mul %s (i64.const 31)) (i64.extend_i32_u (local.get %s)))" % (fold, v)
    fold = "(i64.add %s (i64.add (i64.load offset=0 (i32.const 8)) (i64.load offset=0 (i32.const 1104))))" % fold
    return """(module
  (memory 1)
  (func $h1 (param $x i32) (param $y i32) (result i32)
    (i32.store offset=40 (i32.const 0) (i32.add (i32.load offset=40 (i32.const 0)) (local.get $x)))
    (i32.xor (i32.rotl (local.get $x) (i32.const 5)) (i32.mul (local.get $y) (i32.const 0x9E3779B9))))
  (func $h2 (param $x i64) (param $y i32) (result i64)
    (if (result i64) (i32.and (local.get $y) (i32.const 1))
      (then (i64.mul (local.get $x) (i64.const 0x100000001B3)))
      (else (i64.xor (local.get $x) (i64.extend_i32_s (local.get $y))))))
  (func (export "f") (param $a i32) (param $b i32) (param $c i64) (param $d i64) (result i64) %s
    %s
    %s)
)""" % (locs, body, fold)
