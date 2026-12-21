import json
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
W, H = 1920, 1080
BG = (13, 17, 23)
FG = (230, 237, 243)
DIM = (139, 148, 158)
BLUE = (88, 166, 255)
GREEN = (63, 185, 80)
FONTS = "/usr/share/fonts/opentype/inter/"


def font(name, size):
    return ImageFont.truetype(os.path.join(FONTS, name), size)


def base():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 10], fill=BLUE)
    return img, d


def center(d, y, text, f, fill):
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, y), text, font=f, fill=fill)


def title_card(path):
    img, d = base()
    center(d, 330, "wasm2sql", font("Inter-Bold.otf", 150), FG)
    d.rectangle([W / 2 - 60, 540, W / 2 + 60, 548], fill=BLUE)
    center(d, 600, "video, 3D and QR codes rendered by one SQL query", font("Inter-SemiBold.otf", 64), FG)
    center(d, 700, "C programs compiled to WebAssembly, then to one WITH RECURSIVE query that SQLite runs",
           font("Inter-Regular.otf", 38), DIM)
    img.save(path)


def secs(s):
    if s >= 60:
        return "%d min %d s" % (s // 60, round(s % 60))
    return "%.1f s" % s


def results_card(path, res):
    img, d = base()
    center(d, 90, "Measured on a shared 4 core Linux box, SQLite 3.45 and Postgres 16, one thread",
           font("Inter-Regular.otf", 34), DIM)
    center(d, 150, "Every output is byte for byte the same as the wasm run natively in wasmtime",
           font("Inter-SemiBold.otf", 40), GREEN)
    head = font("Inter-SemiBold.otf", 36)
    cellf = font("Inter-Regular.otf", 36)
    cols = [140, 700, 1000, 1280, 1560]
    y = 260
    for x, t in zip(cols, ["program", "database", "steps", "rows out", "wall time"]):
        d.text((x, y), t, font=head, fill=DIM)
    y += 70
    d.line([140, y - 12, 1800, y - 12], fill=(48, 54, 61), width=2)
    rows = []
    q = res.get("qr/sqlite")
    if q:
        rows.append(("QR code, %d x %d modules" % (q["modules"], q["modules"]), "SQLite", q))
    q = res.get("qr/postgres")
    if q:
        rows.append(("", "Postgres", q))
    r = res.get("raytrace/sqlite")
    if r:
        rows.append(("raytrace %d x %d" % (r["width"], r["height"]), "SQLite", r))
    r = res.get("raytrace_small/postgres")
    if r:
        rows.append(("raytrace %d x %d" % (r["width"], r["height"]), "Postgres", r))
    v = res.get("clip/sqlite")
    if v:
        rows.append(("MPEG-1, %d frames %dx%d" % (v["frames"], v["width"], v["height"]), "SQLite", v))
    v = res.get("clip3/postgres")
    if v:
        rows.append(("MPEG-1, %d frames" % v["frames"], "Postgres", v))
    for name, db, item in rows:
        vals = [name, db, "{:,}".format(item["steps"]), "{:,}".format(item["rows"]), secs(item["seconds"])]
        for x, t in zip(cols, vals):
            d.text((x, y), t, font=cellf, fill=FG)
        y += 72
    v = res.get("clip/sqlite")
    if v:
        center(d, y + 50, "%.1f s per video frame in SQLite, about %s wasm steps per frame" % (
            v["seconds_per_frame"], "{:,}".format(v["steps"] // v["frames"])), font("Inter-Regular.otf", 36), DIM)
    img.save(path)


def end_card(path):
    img, d = base()
    center(d, 420, "github.com/zaydmulani09/wasm2sql", font("Inter-Bold.otf", 96), FG)
    d.rectangle([W / 2 - 60, 580, W / 2 + 60, 588], fill=BLUE)
    center(d, 640, "MIT licensed. QR: Nayuki qrcodegen (MIT). MPEG-1: phoboslab pl_mpeg (MIT).",
           font("Inter-Regular.otf", 36), DIM)
    center(d, 700, "Big Buck Bunny (c) Blender Foundation, CC BY 3.0", font("Inter-Regular.otf", 36), DIM)
    img.save(path)


def run(cmd):
    subprocess.run(cmd, check=True)


def still(png, seconds, out):
    run(["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-i", png, "-t", str(seconds), "-r", "30",
         "-vf", "fade=t=in:st=0:d=0.4,fade=t=out:st=%.2f:d=0.4,format=yuv420p" % (seconds - 0.4),
         "-c:v", "libx264", "-crf", "18", out])


def main():
    cast = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "wow.cast")
    results = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "examples", "wow", "out", "results.json")
    out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(HERE, "wow.mp4")
    with open(results) as f:
        res = json.load(f)
    tmp = tempfile.mkdtemp()
    try:
        title_card(os.path.join(tmp, "title.png"))
        results_card(os.path.join(tmp, "results.png"), res)
        end_card(os.path.join(tmp, "end.png"))
        still(os.path.join(tmp, "title.png"), 4, os.path.join(tmp, "a.mp4"))
        still(os.path.join(tmp, "results.png"), 7, os.path.join(tmp, "c.mp4"))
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
