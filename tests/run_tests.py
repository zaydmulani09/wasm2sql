import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import harness
import spec_ops
from harness import wasm, DBRunner, compare_export


def suites(args):
    out = []
    for t in ("i32", "i64"):
        text, names = spec_ops.int_module(t)
        out.append(("ops_" + t, text, names, args.inputs))
    for name, text in (("memory", spec_ops.MEM_WAT), ("control", spec_ops.CTRL_WAT), ("float", spec_ops.float_module())):
        out.append((name, text, None, args.inputs))
    if args.fuzz:
        import fuzz
        for k in range(args.fuzz):
            out.append(("fuzz%d" % k, fuzz.program(1000 + k), None, max(8, args.inputs // 4)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="sqlite,postgres,duckdb")
    ap.add_argument("--inputs", type=int, default=30)
    ap.add_argument("--only", default=None)
    ap.add_argument("--fuzz", type=int, default=0)
    ap.add_argument("-v", action="store_true")
    args = ap.parse_args()
    dbs = args.db.split(",")
    runner = DBRunner(dbs)
    totals = {db: [0, 0, 0, 0] for db in dbs}
    t0 = time.time()
    for suite, text, names, ninputs in suites(args):
        if args.only and args.only not in suite:
            continue
        data = harness.wat2wasm(text)
        module = wasm.parse(data)
        if names is None:
            names = [n for n, (k, _) in module.exports.items() if k == "func"]
        for name in names:
            rep = compare_export(data, module, name, dbs, runner, ninputs=ninputs, seed=hash(name) & 0xFFFF)
            for db, (n, fails) in rep.items():
                totals[db][0] += 1
                totals[db][2] += n
                if fails:
                    totals[db][1] += 1
                    totals[db][3] += len(fails)
                    print("FAIL %s/%s on %s: %d of %d" % (suite, name, db, len(fails), n))
                    for f in fails[:3]:
                        print("   args=%s expected=%s got=%s" % (f[0], f[1], str(f[2])[:300]))
                elif args.v:
                    print("ok   %s/%s on %s (%d inputs)" % (suite, name, db, n))
    print()
    print("%-10s %8s %8s %8s %8s" % ("database", "tests", "failed", "cases", "failed"))
    for db in dbs:
        t = totals[db]
        print("%-10s %8d %8d %8d %8d" % (db, t[0], t[1], t[2], t[3]))
    print("time %.1fs" % (time.time() - t0))
    return 1 if any(totals[db][1] for db in dbs) else 0


if __name__ == "__main__":
    sys.exit(main())
