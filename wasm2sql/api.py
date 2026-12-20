from . import wasm
from .compiler import Compiler, Options, CompileError
from .assemble import build
from .softfloat import attach as attach_softfloat


def load(path):
    with open(path, "rb") as f:
        return wasm.parse(f.read())


def resolve_buffer(module, buf):
    if buf is None:
        return None
    if isinstance(buf, int):
        return buf
    if str(buf).isdigit():
        return int(buf)
    exp = module.exports.get(buf)
    if exp is None or exp[0] != "global":
        raise CompileError("buffer %r is not a number or an exported global" % buf)
    return module.globals[exp[1]]["init"]


def compile_module(module, export, dialect, opts=None):
    module = attach_softfloat(module)
    c = Compiler(module, dialect, export, opts)
    c.compile()
    return c


def to_sql(module, export, dialect, args=(), input_sql=None, input_kind="blob", buffer=None, output="int",
           raw=False, max_steps=None, opts=None):
    c = compile_module(module, export, dialect, opts)
    buf = resolve_buffer(module, buffer)
    sql = build(c, args=args, input_sql=input_sql, input_kind=input_kind, buf=buf, out=output, raw=raw,
                max_steps=max_steps)
    return c, sql
