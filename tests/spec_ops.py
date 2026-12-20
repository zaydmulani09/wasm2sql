I32_BIN = ["add", "sub", "mul", "div_s", "div_u", "rem_s", "rem_u", "and", "or", "xor", "shl", "shr_s", "shr_u",
           "rotl", "rotr", "eq", "ne", "lt_s", "lt_u", "gt_s", "gt_u", "le_s", "le_u", "ge_s", "ge_u"]
I32_UN = ["eqz", "clz", "ctz", "popcnt", "extend8_s", "extend16_s"]
I64_UN = ["eqz", "clz", "ctz", "popcnt", "extend8_s", "extend16_s", "extend32_s"]
CMP = {"eq", "ne", "lt_s", "lt_u", "gt_s", "gt_u", "le_s", "le_u", "ge_s", "ge_u", "eqz"}

C32 = [0, 1, 3, 7, 31, 32, 255, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x9E3779B9, 65536, 12345]
C64 = [0, 1, 3, 31, 32, 33, 63, 64, -1, -(1 << 63), (1 << 63) - 1, 0x100000001, -0x61C8864680B583EB, 1000000007]


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


def int_module(t):
    consts = C32 if t == "i32" else C64
    lines = ["(module"]
    names = []
    for op in I32_BIN:
        rt = "i32" if op in CMP else t
        lines.append('(func (export "%s") (param %s %s) (result %s) local.get 0 local.get 1 %s.%s)' % (op, t, t, rt, t, op))
        names.append(op)
        for k, c in enumerate(consts):
            cv = s32(c) if t == "i32" else c
            lines.append('(func (export "%s_c%d") (param %s) (result %s) local.get 0 %s.const %d %s.%s)' % (op, k, t, rt, t, cv, t, op))
            names.append("%s_c%d" % (op, k))
        cv = s32(consts[8]) if t == "i32" else consts[9]
        lines.append('(func (export "%s_lc") (param %s) (result %s) %s.const %d local.get 0 %s.%s)' % (op, t, rt, t, cv, t, op))
        names.append("%s_lc" % op)
    for op in (I32_UN if t == "i32" else I64_UN):
        rt = "i32" if op in CMP else t
        lines.append('(func (export "u_%s") (param %s) (result %s) local.get 0 %s.%s)' % (op, t, rt, t, op))
        names.append("u_" + op)
    lines.append('(func (export "clzshl") (param %s) (result %s) local.get 0 %s.clz local.get 0 %s.ctz %s.const 20 %s.shl %s.add %s.const 3 %s.shl)' % ((t,) * 9))
    names.append("clzshl")
    if t == "i64":
        lines.append('(func (export "wrap") (param i64) (result i32) local.get 0 i32.wrap_i64)')
        lines.append('(func (export "ext_s") (param i32) (result i64) local.get 0 i64.extend_i32_s)')
        lines.append('(func (export "ext_u") (param i32) (result i64) local.get 0 i64.extend_i32_u)')
        names += ["wrap", "ext_s", "ext_u"]
    lines.append(")")
    return "\n".join(lines), names


MEM_WAT = """(module
  (memory 1 4)
  (data (i32.const 16) "\\01\\02\\03\\04\\05\\06\\07\\08\\f0\\e1\\d2\\c3\\b4\\a5\\96\\87hello world")
  (func (export "ld_data") (param i32) (result i64)
    (i64.add (i64.load offset=16 (i32.and (local.get 0) (i32.const 15)))
      (i64.add (i64.extend_i32_u (i32.load8_s offset=16 (i32.and (local.get 0) (i32.const 31))))
               (i64.load16_s offset=17 (i32.and (local.get 0) (i32.const 7))))))
  (func (export "st_ld") (param $a i32) (param $v i64) (result i64)
    (local $p i32)
    (local.set $p (i32.and (local.get $a) (i32.const 1023)))
    (i64.store offset=100 (local.get $p) (local.get $v))
    (i32.store8 offset=101 (local.get $p) (i32.wrap_i64 (local.get $v)))
    (i64.store16 offset=104 (local.get $p) (i64.shr_u (local.get $v) (i64.const 7)))
    (i64.add
      (i64.add (i64.load offset=100 (local.get $p)) (i64.load32_s offset=102 (local.get $p)))
      (i64.add (i64.load32_u offset=103 (local.get $p))
        (i64.add (i64.extend_i32_s (i32.load16_s offset=105 (local.get $p)))
          (i64.add (i64.load8_u offset=107 (local.get $p)) (i64.extend_i32_u (i32.load16_u offset=99 (local.get $p))))))))
  (func (export "st_ld32") (param $a i32) (param $v i32) (result i32)
    (i32.store offset=3 (local.get $a) (local.get $v))
    (i32.store16 offset=5 (local.get $a) (i32.const 0xbeef))
    (i32.add (i32.load offset=3 (local.get $a)) (i32.load8_s offset=6 (local.get $a))))
  (func (export "far") (param $a i32) (param $v i32) (result i32)
    (i32.store (i32.and (local.get $a) (i32.const 65532)) (local.get $v))
    (i32.add (i32.load (i32.and (local.get $a) (i32.const 65532))) (i32.load (i32.const 60000))))
  (func (export "oob") (param $a i32) (result i32)
    (i32.load (i32.add (local.get $a) (i32.const 65530))))
  (func (export "oob_st") (param $a i32) (param $v i32)
    (i32.store16 offset=65534 (local.get $a) (local.get $v)))
  (func (export "grow") (param $n i32) (result i32)
    (local $old i32)
    (local.set $old (memory.grow (i32.and (local.get $n) (i32.const 7))))
    (i32.add (i32.mul (local.get $old) (i32.const 1000)) (memory.size)))
  (func (export "grow_store") (param $n i32) (param $v i32) (result i32)
    (drop (memory.grow (i32.const 1)))
    (i32.store (i32.add (i32.const 70000) (i32.and (local.get $n) (i32.const 1023))) (local.get $v))
    (i32.load (i32.add (i32.const 70000) (i32.and (local.get $n) (i32.const 1023)))))
  (func (export "fill") (param $d i32) (param $v i32) (param $n i32) (result i64)
    (local $i i32) (local $s i64)
    (local.set $d (i32.and (local.get $d) (i32.const 255)))
    (local.set $n (i32.and (local.get $n) (i32.const 63)))
    (memory.fill (i32.add (local.get $d) (i32.const 200)) (local.get $v) (local.get $n))
    (block $b (loop $l
      (br_if $b (i32.ge_u (local.get $i) (i32.const 80)))
      (local.set $s (i64.add (i64.mul (local.get $s) (i64.const 31))
         (i64.load8_u offset=200 (i32.add (local.get $d) (i32.sub (local.get $i) (i32.const 8))))))
      (local.set $i (i32.add (local.get $i) (i32.const 1)))
      (br $l)))
    (local.get $s))
  (func (export "copy") (param $d i32) (param $s i32) (param $n i32) (result i64)
    (local $i i32) (local $acc i64)
    (block $b (loop $l
      (br_if $b (i32.ge_u (local.get $i) (i32.const 64)))
      (i32.store8 offset=300 (local.get $i) (i32.add (local.get $i) (i32.const 7)))
      (local.set $i (i32.add (local.get $i) (i32.const 1)))
      (br $l)))
    (memory.copy (i32.add (i32.const 300) (i32.and (local.get $d) (i32.const 31)))
                 (i32.add (i32.const 300) (i32.and (local.get $s) (i32.const 31)))
                 (i32.and (local.get $n) (i32.const 31)))
    (local.set $i (i32.const 0))
    (block $b (loop $l
      (br_if $b (i32.ge_u (local.get $i) (i32.const 64)))
      (local.set $acc (i64.add (i64.mul (local.get $acc) (i64.const 131)) (i64.load8_u offset=300 (local.get $i))))
      (local.set $i (i32.add (local.get $i) (i32.const 1)))
      (br $l)))
    (local.get $acc))
  (func (export "copy_oob") (param $d i32) (param $n i32)
    (memory.copy (local.get $d) (i32.const 0) (local.get $n)))
  (func (export "size") (result i32) (memory.size))
)"""


CTRL_WAT = """(module
  (type $t2 (func (param i32 i32) (result i32)))
  (type $t1 (func (param i32) (result i32)))
  (table 8 funcref)
  (elem (i32.const 0) $add $sub $mul $neg $add)
  (global $g (mut i32) (i32.const 5))
  (global $h (mut i64) (i64.const -7))
  (func $add (type $t2) (i32.add (local.get 0) (local.get 1)))
  (func $sub (type $t2) (i32.sub (local.get 0) (local.get 1)))
  (func $mul (type $t2) (i32.mul (local.get 0) (local.get 1)))
  (func $neg (type $t1) (i32.sub (i32.const 0) (local.get 0)))
  (func (export "indirect") (param $i i32) (param $a i32) (param $b i32) (result i32)
    (call_indirect (type $t2) (local.get $a) (local.get $b) (i32.and (local.get $i) (i32.const 7))))
  (func (export "brtable") (param $x i32) (result i32)
    (block $d (block $c (block $b (block $a
      (br_table $a $b $c $a $d (local.get $x)))
      (return (i32.const 100)))
      (return (i32.const 200)))
      (return (i32.const 300)))
    (i32.const 400))
  (func (export "brtable_val") (param $x i32) (result i32)
    (block $out (result i32)
      (block $b (result i32)
        (block $a (result i32)
          (br_table $a $b $out (i32.mul (local.get $x) (i32.const 3)) (i32.and (local.get $x) (i32.const 3))))
        (i32.add (i32.const 1000)))
      (i32.add (i32.const 50000))))
  (func (export "nested") (param $x i32) (param $y i32) (result i32)
    (local $i i32) (local $acc i32)
    (block $exit
      (loop $outer
        (br_if $exit (i32.ge_u (local.get $i) (i32.and (local.get $y) (i32.const 15))))
        (block $skip
          (br_if $skip (i32.eqz (i32.and (local.get $i) (i32.const 1))))
          (local.set $acc (i32.add (local.get $acc) (i32.mul (local.get $x) (local.get $i)))))
        (local.set $acc (i32.xor (local.get $acc) (i32.rotl (local.get $acc) (local.get $i))))
        (local.set $i (i32.add (local.get $i) (i32.const 1)))
        (br $outer)))
    (local.get $acc))
  (func (export "ifelse") (param $x i32) (result i32)
    (if (result i32) (i32.lt_s (local.get $x) (i32.const 0))
      (then (if (result i32) (i32.lt_s (local.get $x) (i32.const -1000)) (then (i32.const -2)) (else (i32.const -1))))
      (else (if (result i32) (local.get $x) (then (i32.const 1)) (else (i32.const 0))))))
  (func (export "sel") (param $x i32) (param $y i64) (result i64)
    (select (local.get $y) (i64.mul (local.get $y) (i64.const 3)) (i32.and (local.get $x) (i32.const 1))))
  (func $fib (param $n i32) (result i32)
    (if (result i32) (i32.lt_u (local.get $n) (i32.const 2))
      (then (local.get $n))
      (else (i32.add (call $fib (i32.sub (local.get $n) (i32.const 1))) (call $fib (i32.sub (local.get $n) (i32.const 2)))))))
  (func (export "fibr") (param $n i32) (result i32) (call $fib (i32.and (local.get $n) (i32.const 15))))
  (func $even (param $n i32) (result i32)
    (if (result i32) (i32.eqz (local.get $n)) (then (i32.const 1)) (else (call $odd (i32.sub (local.get $n) (i32.const 1))))))
  (func $odd (param $n i32) (result i32)
    (if (result i32) (i32.eqz (local.get $n)) (then (i32.const 0)) (else (call $even (i32.sub (local.get $n) (i32.const 1))))))
  (func (export "parity") (param $n i32) (result i32)
    (i32.add (i32.mul (call $even (i32.and (local.get $n) (i32.const 63))) (i32.const 10)) (local.get $n)))
  (func $many (param i32 i64 i32 i64 i32 i64 i32) (result i64)
    (i64.add (i64.extend_i32_u (local.get 0))
      (i64.add (i64.mul (local.get 1) (i64.const 3))
        (i64.add (i64.extend_i32_s (local.get 2))
          (i64.add (i64.xor (local.get 3) (local.get 5))
            (i64.extend_i32_u (i32.add (local.get 4) (local.get 6))))))))
  (func (export "manyargs") (param $a i32) (param $b i64) (result i64)
    (local $keep i64)
    (local.set $keep (i64.mul (local.get $b) (i64.const 7)))
    (i64.add (local.get $keep)
      (call $many (local.get $a) (local.get $b) (i32.const -3) (local.get $keep) (i32.const 9) (i64.const 11) (local.get $a))))
  (func $pair (param i32) (result i32 i32) (local.get 0) (i32.mul (local.get 0) (local.get 0)))
  (func (export "multivalue") (param $x i32) (result i32)
    (local $a i32) (local $b i32)
    (call $pair (local.get $x))
    (local.set $b) (local.set $a)
    (i32.sub (local.get $b) (local.get $a)))
  (func (export "stackkeep") (param $x i32) (result i32)
    (i32.add (i32.mul (local.get $x) (i32.const 3)) (i32.add (call $fib (i32.const 7)) (local.get $x))))
  (func (export "globals") (param $x i32) (result i64)
    (global.set $g (i32.add (global.get $g) (local.get $x)))
    (global.set $h (i64.mul (global.get $h) (i64.extend_i32_s (global.get $g))))
    (i64.add (global.get $h) (i64.extend_i32_u (global.get $g))))
  (func (export "trap_unreachable") (param $x i32) (result i32)
    (if (i32.eq (local.get $x) (i32.const 7)) (then unreachable))
    (local.get $x))
  (func (export "early") (param $x i32) (result i32)
    (local $i i32)
    (loop $l
      (if (i32.gt_u (local.get $i) (i32.and (local.get $x) (i32.const 31))) (then (return (local.get $i))))
      (local.set $i (i32.add (local.get $i) (i32.const 3)))
      (br $l))
    (i32.const -1))
  (func (export "blockparam") (param $x i32) (result i32)
    (local.get $x)
    (block (param i32) (result i32)
      (i32.const 5)
      (i32.add))
    (loop (param i32) (result i32)
      (i32.const 1)
      (i32.shl)))
  (func (export "deep") (param $n i32) (result i32)
    (call $sumto (i32.and (local.get $n) (i32.const 255))))
  (func $sumto (param $n i32) (result i32)
    (if (result i32) (i32.eqz (local.get $n)) (then (i32.const 0))
      (else (i32.add (local.get $n) (call $sumto (i32.sub (local.get $n) (i32.const 1)))))))
)"""


def float_module():
    lines = ["(module"]
    for t in ("f32", "f64"):
        for op in ["add", "sub", "mul", "div", "min", "max", "copysign"]:
            lines.append('(func (export "%s_%s") (param %s %s) (result %s) local.get 0 local.get 1 %s.%s)' % (t, op, t, t, t, t, op))
        for op in ["eq", "ne", "lt", "gt", "le", "ge"]:
            lines.append('(func (export "%s_%s") (param %s %s) (result i32) local.get 0 local.get 1 %s.%s)' % (t, op, t, t, t, op))
        for op in ["abs", "neg", "ceil", "floor", "trunc", "nearest", "sqrt"]:
            lines.append('(func (export "%s_%s") (param %s) (result %s) local.get 0 %s.%s)' % (t, op, t, t, t, op))
        for it in ("i32", "i64"):
            for sg in "su":
                lines.append('(func (export "%s_conv_%s_%s") (param %s) (result %s) local.get 0 %s.convert_%s_%s)' % (t, it, sg, it, t, t, it, sg))
                lines.append('(func (export "%s_trunc_%s_%s") (param %s) (result %s) local.get 0 %s.trunc_%s_%s)' % (it, t, sg, t, it, it, t, sg))
                lines.append('(func (export "%s_tsat_%s_%s") (param %s) (result %s) local.get 0 %s.trunc_sat_%s_%s)' % (it, t, sg, t, it, it, t, sg))
    lines.append('(func (export "promote") (param f32) (result f64) local.get 0 f64.promote_f32)')
    lines.append('(func (export "demote") (param f64) (result f32) local.get 0 f32.demote_f64)')
    lines.append('(func (export "reinterp") (param f64) (result i64) local.get 0 i64.reinterpret_f64)')
    lines.append('''(func (export "poly") (param $x f64) (param $n i32) (result f64) (local $acc f64) (local $i i32)
      (local.set $acc (f64.const 1))
      (block $b (loop $l (br_if $b (i32.ge_u (local.get $i) (i32.and (local.get $n) (i32.const 7))))
        (local.set $acc (f64.add (f64.mul (local.get $acc) (local.get $x)) (f64.const 0.5)))
        (local.set $i (i32.add (local.get $i) (i32.const 1))) (br $l)))
      (f64.div (local.get $acc) (f64.sqrt (f64.add (f64.abs (local.get $x)) (f64.const 1)))))''')
    lines.append(")")
    return "\n".join(lines)
