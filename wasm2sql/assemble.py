from .sqlgen import M32


def reverse_blob(d, x):
    if d.name == "sqlite":
        return ("(SELECT unhex(coalesce(group_concat(hex(substr(w2s_b, w2s_i, 1)), '' ORDER BY w2s_i DESC), '')) "
                "FROM (SELECT %s AS w2s_b) JOIN (WITH RECURSIVE w2s_c(w2s_i, w2s_n) AS (SELECT 1, length(%s) UNION ALL "
                "SELECT w2s_i + 1, w2s_n FROM w2s_c WHERE w2s_i < w2s_n) SELECT w2s_i FROM w2s_c) "
                "WHERE w2s_i <= length(w2s_b))") % (x, x)
    if d.name == "postgres":
        return ("(SELECT coalesce(string_agg(substring(w2s_b from w2s_i for 1), ''::bytea ORDER BY w2s_i DESC), ''::bytea) "
                "FROM (SELECT %s AS w2s_b) w2s_t, generate_series(1, length(w2s_b)) w2s_i)") % x
    return ("list_transform([%s], lambda w2s_b: unhex(array_to_string(list_reverse(list_transform("
            "range(1, octet_length(w2s_b) + 1), lambda w2s_i: hex(w2s_b[w2s_i:w2s_i]))), '')))[1]") % x


def blob_to_text(d, x):
    if d.name == "sqlite":
        return "CAST(%s AS TEXT)" % x
    if d.name == "postgres":
        return "convert_from(%s, 'UTF8')" % x
    return "decode(%s)" % x


def text_to_blob(d, x):
    if d.name == "sqlite":
        return "CAST(%s AS BLOB)" % x
    if d.name == "postgres":
        return "convert_to(%s, 'UTF8')" % x
    return "encode(%s)" % x


def blob_to_hex(d, x):
    if d.name == "postgres":
        return "encode(%s, 'hex')" % x
    return "lower(hex(%s))" % x


def signed32(d, x):
    return "(((%s + 2147483648) & 4294967295) - 2147483648)" % x


def split_lines(d, t):
    if d.name == "sqlite":
        cte = ("w2s_lines(w2s_no, line, w2s_rest) AS (SELECT 0, NULL, (SELECT %s FROM s WHERE pc < 0) "
               "UNION ALL SELECT w2s_no + 1, CASE WHEN instr(w2s_rest, char(10)) > 0 THEN substr(w2s_rest, 1, instr(w2s_rest, char(10)) - 1) ELSE w2s_rest END, "
               "CASE WHEN instr(w2s_rest, char(10)) > 0 THEN substr(w2s_rest, instr(w2s_rest, char(10)) + 1) ELSE '' END "
               "FROM w2s_lines WHERE w2s_rest <> '')") % t
        return cte, "SELECT line FROM w2s_lines WHERE w2s_no > 0 ORDER BY w2s_no"
    if d.name == "postgres":
        return None, ("SELECT w2s_x.line FROM (SELECT %s AS w2s_t FROM s WHERE pc < 0) w2s_a, "
                      "regexp_split_to_table(CASE WHEN right(w2s_a.w2s_t, 1) = E'\\n' THEN left(w2s_a.w2s_t, -1) ELSE w2s_a.w2s_t END, E'\\n') "
                      "WITH ORDINALITY AS w2s_x(line, w2s_no) WHERE w2s_a.w2s_t <> '' ORDER BY w2s_x.w2s_no") % t
    return None, ("SELECT unnest(string_split(CASE WHEN suffix(w2s_t, chr(10)) THEN left(w2s_t, length(w2s_t) - 1) ELSE w2s_t END, chr(10))) AS line "
                  "FROM (SELECT %s AS w2s_t FROM s WHERE pc < 0) WHERE w2s_t <> ''") % t


def init_image(c):
    img = bytearray()
    for dseg in c.mod.datas:
        if dseg["mode"] != "active":
            continue
        off = dseg["offset"]
        b = dseg["bytes"]
        if off + len(b) > len(img):
            img.extend(b"\0" * (off + len(b) - len(img)))
        img[off:off + len(b)] = b
    while img and img[-1] == 0:
        img.pop()
    if not img:
        img.append(0)
    return bytes(img)


def dispatch(name, entries, lo, hi):
    if not entries:
        return name
    if len(entries) == 1:
        sid, expr = entries[0]
        if lo == sid and hi == sid + 1:
            return expr
        return "CASE WHEN pc = %d THEN %s ELSE %s END" % (sid, expr, name)
    mid = len(entries) // 2
    split = entries[mid][0]
    return "CASE WHEN pc < %d THEN %s ELSE %s END" % (
        split, dispatch(name, entries[:mid], lo, split), dispatch(name, entries[mid:], split, hi))


def sqlite_groups(cols, per, nseg):
    size = max(8, -(-nseg // 400))
    bycol = {col: dict(per.get(col, [])) for col in cols}
    groups = []
    for lo in range(0, nseg, size):
        hi = min(nseg, lo + size)
        exprs = []
        for col in cols:
            if col == "n":
                exprs.append("n + 1")
                continue
            arms = [(k, bycol[col][k]) for k in range(lo, hi) if k in bycol[col]]
            if not arms:
                exprs.append(col)
            elif len(arms) == hi - lo == 1:
                exprs.append(arms[0][1])
            else:
                exprs.append("CASE pc %s ELSE %s END" % (" ".join("WHEN %d THEN %s" % a for a in arms), col))
        groups.append((lo, hi, exprs))
    return groups


def columns(c):
    cols = ["pc", "n", "cs", "m", "ml"]
    if not c.ms_const:
        cols.append("ms")
    cols.append("o")
    cols += ["g%d" % g for g in c.mutglobals]
    cols += ["r%d" % i for i in range(c.nregs)]
    return cols


def arg_sql(c, i, v):
    t = c.target.params[i]
    if isinstance(v, str):
        if t in ("i32", "f32"):
            return "(%s & 4294967295)" % v
        return v
    if t in ("i32", "f32"):
        return str(int(v) & M32)
    v = int(v)
    if v == -(1 << 63):
        return "(-9223372036854775807-1)"
    return "(%d)" % v if v < 0 else str(v)


def build(c, args=(), input_sql=None, input_kind="blob", buf=None, out="int", raw=False, max_steps=None, batch=None,
          source=None):
    d = c.d
    cols = columns(c)
    per = {}
    for s in c.segs:
        if s.cols is None:
            continue
        for k, v in s.cols.items():
            per.setdefault(k, []).append((s.id, v.sql if v.blob else c.cval(v)))
    nseg = len(c.segs)
    if d.name == "sqlite":
        groups = sqlite_groups(cols, per, nseg)
        step = None
    else:
        step = []
        for col in cols:
            if col == "n":
                step.append("n + 1")
                continue
            e = dispatch(col, sorted(per.get(col, [])), 0, nseg)
            if col not in ("m", "o", "cs"):
                e = "CAST(%s AS BIGINT)" % e
            step.append(e)
    img = init_image(c)
    rev = bytes(reversed(img))
    nparams = len(c.target.params)
    regs = ["0"] * c.nregs
    m0 = d.blob_lit(rev)
    ml0 = str(len(img))
    if input_sql is not None:
        if buf is None:
            raise ValueError("an input blob needs a buffer address")
        blob = text_to_blob(d, input_sql) if input_kind == "text" else input_sql
        ln = d.blob_len(blob)
        m0 = d.store(m0, True, ml0, str(buf), ln, reverse_blob(d, blob))
        ml0 = "%s(%d, %d + %s)" % ("max" if d.name == "sqlite" else "greatest", len(img), buf, ln)
        if nparams == 2:
            regs[0] = str(buf)
            regs[1] = ln
        elif nparams == 1:
            regs[0] = ln
        else:
            raise ValueError("buffer mode needs an export taking (ptr, len) or (len)")
    elif batch is not None or source is not None:
        for i in range(nparams):
            regs[i] = arg_sql(c, i, "w2s_v.a%d" % i)
    else:
        if len(args) != nparams:
            raise ValueError("export takes %d arguments, got %d" % (nparams, len(args)))
        for i, v in enumerate(args):
            regs[i] = arg_sql(c, i, v)
    init = {
        "pc": str(c.fns[-1].entry.id),
        "n": "0",
        "cs": d.cs_init(),
        "m": m0,
        "ml": ml0,
        "ms": str(c.init_pages),
        "o": d.blob_lit(b""),
    }
    for g in c.mutglobals:
        gv = c.mod.globals[g]["init"]
        init["g%d" % g] = "(%d)" % gv if gv < 0 else str(gv)
    for i in range(c.nregs):
        init["r%d" % i] = regs[i]
    ivals = []
    for col in cols:
        v = init[col]
        if d.name == "postgres":
            if col in ("m", "o"):
                v = "(%s)::bytea" % v
            elif col != "cs":
                v = "(%s)::int8" % v
        elif d.name == "duckdb":
            if col in ("m", "o"):
                v = "CAST(%s AS BLOB)" % v
            elif col != "cs":
                v = "CAST(%s AS BIGINT)" % v
        ivals.append(v)
    extra = " AND n < %d" % max_steps if max_steps else ""
    where = "pc >= 0" + extra
    multi = batch is not None or source is not None
    key = "w2s_k, " if d.name == "duckdb" or multi else ""
    head = "WITH RECURSIVE s(%s%s)" % (key, ", ".join(cols))
    if d.name == "duckdb":
        head += " USING KEY (w2s_k)"
    src = ""
    k0 = "0, "
    if batch is not None:
        rows = []
        for j, a in enumerate(batch):
            if len(a) != nparams:
                raise ValueError("export takes %d arguments, got %d" % (nparams, len(a)))
            rows.append("SELECT %d AS w2s_k%s" % (j, "".join(", %s AS a%d" % (arg_sql(c, i, v), i) for i, v in enumerate(a))))
        src = "\nFROM (%s) w2s_v" % " UNION ALL ".join(rows)
        k0 = "w2s_v.w2s_k, "
    if source is not None:
        src = "\nFROM (%s) w2s_v" % source
        k0 = "w2s_v.w2s_k, "
    if step is not None:
        rec = "SELECT %s%s\nFROM s WHERE %s" % ("w2s_k, " if key else "", ",\n".join(step), where)
    else:
        rec = "\nUNION ALL\n".join("SELECT %s%s\nFROM s WHERE pc >= %d AND pc < %d%s" % (
            "w2s_k, " if key else "", ",\n".join(g), lo, hi, extra) for lo, hi, g in groups)
    body = "%s AS (\nSELECT %s%s%s\nUNION ALL\n%s\n)" % (
        head, k0 if key else "", ",\n".join(ivals), src, rec)
    res = c.target.results
    outs = []
    for i, t in enumerate(res):
        x = "r%d" % i
        outs.append((signed32(d, x) if t in ("i32", "f32") else x) + " AS result%s" % ("" if i == 0 else i))
    stdout = blob_to_text(d, reverse_blob(d, "o"))
    if raw:
        sel = outs + ["%s AS stdout" % stdout, "n AS steps", "pc"]
        if multi:
            sel = ["w2s_k"] + sel
        if out in ("blob", "text", "hex") and buf is not None:
            sel.append("%s AS output" % output_expr(c, out, buf))
        last = "pc < 0 OR n >= %d" % max_steps if max_steps else "pc < 0"
        order = " ORDER BY w2s_k" if multi else ""
        return "%s\nSELECT %s FROM s WHERE %s%s" % (body, ", ".join(sel), last, order)
    if out == "stdout":
        extra, sel = split_lines(d, stdout)
        if extra:
            return "%s,\n%s\n%s" % (body, extra, sel)
        return "%s\n%s" % (body, sel)
    order = " ORDER BY w2s_k" if multi else ""
    if out in ("blob", "text", "hex"):
        return "%s\nSELECT %s AS output FROM s WHERE pc < 0%s" % (body, output_expr(c, out, buf), order)
    if out == "none" or not outs:
        return "%s\nSELECT n AS steps FROM s WHERE pc < 0%s" % (body, order)
    return "%s\nSELECT %s FROM s WHERE pc < 0%s" % (body, ", ".join(outs), order)


def function_sql(c, name, buf=None, out="int", input_kind="blob"):
    d = c.d
    params = c.target.params
    if buf is not None:
        argdecl = [("input", "text" if input_kind == "text" else "blob")]
    else:
        argdecl = [("a%d" % i, "int") for i in range(len(params))]
    if d.name == "postgres":
        types = {"text": "text", "blob": "bytea", "int": "bigint"}
        decl = ", ".join("%s %s" % (n, types[t]) for n, t in argdecl)
        if buf is not None:
            q = build(c, input_sql="input", input_kind=input_kind, buf=buf, out=out)
        else:
            q = build(c, args=["a%d" % i for i in range(len(params))], out=out)
        rt = {"int": "bigint", "stdout": "SETOF text", "text": "text", "hex": "text", "blob": "bytea", "none": "bigint"}[out]
        return "CREATE OR REPLACE FUNCTION %s(%s) RETURNS %s LANGUAGE sql AS $w2s$\n%s\n$w2s$" % (name, decl, rt, q)
    if d.name == "duckdb":
        decl = ", ".join(n for n, _ in argdecl)
        if buf is not None:
            q = build(c, input_sql="input", input_kind=input_kind, buf=buf, out=out)
        else:
            q = build(c, args=["a%d" % i for i in range(len(params))], out=out)
        if out == "stdout":
            return "CREATE OR REPLACE MACRO %s(%s) AS TABLE\n%s" % (name, decl, q)
        return "CREATE OR REPLACE MACRO %s(%s) AS (\n%s\n)" % (name, decl, q)
    cols = ", ".join("%s %s" % (n, {"text": "TEXT", "blob": "BLOB", "int": "INTEGER"}[t]) for n, t in argdecl)
    src = "SELECT rowid AS w2s_k, * FROM %s_args" % name
    if buf is not None:
        q = build(c, input_sql="w2s_v.input", input_kind=input_kind, buf=buf, out=out, source=src)
    else:
        q = build(c, out=out, source=src)
    return "CREATE TABLE IF NOT EXISTS %s_args(%s);\nDROP VIEW IF EXISTS %s;\nCREATE VIEW %s AS\n%s" % (name, cols, name, name, q)


def output_expr(c, out, buf):
    d = c.d
    rng = d.readrange("m", "ml", str(buf), "r0")
    b = reverse_blob(d, rng)
    if out == "text":
        return blob_to_text(d, b)
    if out == "hex":
        return blob_to_hex(d, b)
    return b
