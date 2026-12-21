import json
import os
import shutil
import sys
import tempfile

from PIL import ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import make_wow_video as mw
from make_wow_video import W, FG, DIM, BLUE, GREEN, base, center, font, run, still


def title_card(path):
    img, d = base()
    center(d, 330, "wasm2sql", font("Inter-Bold.otf", 150), FG)
    d.rectangle([W / 2 - 60, 540, W / 2 + 60, 548], fill=BLUE)
    center(d, 600, "A Python interpreter running inside one SQL query", font("Inter-SemiBold.otf", 64), FG)
    center(d, 700, "MicroPython compiled to WebAssembly, then to one WITH RECURSIVE query that SQLite runs",
           font("Inter-Regular.otf", 38), DIM)
    img.save(path)


def results_card(path, res):
    img, d = base()
    center(d, 90, "Measured on a shared 4 core Linux box, SQLite 3.45, one thread, wall time includes query planning",
           font("Inter-Regular.otf", 32), DIM)
    center(d, 150, "Every output is byte for byte the same as the wasm in wasmtime and as CPython",
           font("Inter-SemiBold.otf", 40), GREEN)
    head = font("Inter-SemiBold.otf", 36)
    cellf = font("Inter-Regular.otf", 36)
    cols = [300, 820, 1180, 1500]
    y = 250
    for x, t in zip(cols, ["program", "steps", "wall time", "steps/s"]):
        d.text((x, y), t, font=head, fill=DIM)
    y += 70
    d.line([300, y - 12, 1700, y - 12], fill=(48, 54, 61), width=2)
    for r in res:
        vals = [r["program"], "{:,}".format(r["steps"]), mw.secs(r["seconds"]), "{:,}".format(int(r["steps"] / r["seconds"]))]
        for x, t in zip(cols, vals):
            d.text((x, y), t, font=cellf, fill=FG)
        y += 64
    center(d, y + 40, "The query is 11 MB of SQL; SQLite needs about 2.7 s to plan it before the first step",
           font("Inter-Regular.otf", 34), DIM)
    img.save(path)


def end_card(path):
    img, d = base()
    center(d, 420, "github.com/zaydmulani09/wasm2sql", font("Inter-Bold.otf", 96), FG)
    d.rectangle([W / 2 - 60, 580, W / 2 + 60, 588], fill=BLUE)
    center(d, 640, "MIT licensed. MicroPython (c) Damien P. George and contributors, MIT license.",
           font("Inter-Regular.otf", 36), DIM)
    img.save(path)


def main():
    cast, results, out = sys.argv[1], sys.argv[2], sys.argv[3]
    with open(results) as f:
        res = json.load(f)
    tmp = tempfile.mkdtemp()
    try:
        title_card(os.path.join(tmp, "title.png"))
        results_card(os.path.join(tmp, "results.png"), res)
        end_card(os.path.join(tmp, "end.png"))
        still(os.path.join(tmp, "title.png"), 4, os.path.join(tmp, "a.mp4"))
        still(os.path.join(tmp, "results.png"), 8, os.path.join(tmp, "c.mp4"))
        still(os.path.join(tmp, "end.png"), 4, os.path.join(tmp, "d.mp4"))
        gif = os.path.join(tmp, "demo.gif")
        agg = shutil.which("agg") or os.path.expanduser("~/.cargo/bin/agg")
        run([agg, "--font-family", "DejaVu Sans Mono", "--font-size", "24", "--line-height", "1.0",
             "--theme", "github-dark", "--fps-cap", "30", "--last-frame-duration", "1", cast, gif])
        run(["ffmpeg", "-loglevel", "error", "-y", "-i", gif, "-r", "30",
             "-vf", "scale=w='min(1920,iw)':h='min(1080,ih)':force_original_aspect_ratio=decrease,"
                    "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x0d1117,format=yuv420p",
             "-c:v", "libx264", "-crf", "20", os.path.join(tmp, "b.mp4")])
        with open(os.path.join(tmp, "list.txt"), "w") as f:
            for p in ["a.mp4", "b.mp4", "c.mp4", "d.mp4"]:
                f.write("file '%s'\n" % os.path.join(tmp, p))
        run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", os.path.join(tmp, "list.txt"),
             "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out])
        print("wrote", out)
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    main()
