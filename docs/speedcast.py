import json
import re
import sys

MARK = re.compile(r"\x1b\]2;w2s-speed ([0-9.]+)\x07")


def main():
    src, dst = sys.argv[1], sys.argv[2]
    with open(src) as f:
        lines = f.read().splitlines()
    header = json.loads(lines[0])
    speed = 1.0
    prev = 0.0
    now = 0.0
    out = [json.dumps(header)]
    for line in lines[1:]:
        t, kind, data = json.loads(line)
        now += (t - prev) / speed
        prev = t
        m = MARK.findall(data)
        if m:
            speed = float(m[-1])
            data = MARK.sub("", data)
        if data:
            out.append(json.dumps([round(now, 4), kind, data]))
    with open(dst, "w") as f:
        f.write("\n".join(out) + "\n")
    print("%.1f s -> %.1f s" % (prev, now))


if __name__ == "__main__":
    main()
