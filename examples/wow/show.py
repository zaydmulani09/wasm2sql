import argparse
import hashlib
import os
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import wow

CSI = "\033["


def cell(top, bottom):
    return "%s38;2;%d;%d;%dm%s48;2;%d;%d;%dm\u2580" % (CSI, top[0], top[1], top[2], CSI, bottom[0], bottom[1], bottom[2])


def text_row(top, bottom, w):
    out = []
    for x in range(w):
        t = top[3 * x:3 * x + 3] if top else b"\0\0\0"
        b = bottom[3 * x:3 * x + 3] if bottom else b"\0\0\0"
        out.append(cell(t, b))
    return "".join(out) + CSI + "0m"


def put(row, col, s):
    sys.stdout.write("%s%d;%dH%s" % (CSI, row, col, s))


def fmt_steps(n):
    return "{:,}".format(n)


def stream(sql):
    db = sqlite3.connect(":memory:")
    t0 = time.perf_counter()
    for step, chunk, done in db.execute(sql):
        yield int(step), bytes(chunk) if chunk is not None else b"", time.perf_counter() - t0


def caption():
    sp = os.environ.get("W2S_SPEED", "1")
    if sp in ("1", "1.0"):
        return ""
    return "   \033[33m[recording sped up %sx here, times shown are real]\033[0m" % sp


def mark(speed):
    speed = os.environ.get("W2S_SPEED", "1") if speed is None else speed
    sys.stdout.write("\033]2;w2s-speed %s\007" % speed)
    sys.stdout.flush()


def band_rows(lines, w, y0, y1, dw):
    from PIL import Image
    img = Image.frombytes("RGB", (w, y1 - y0), b"".join(lines[y0:y1]))
    small = img.resize((dw, 2), Image.BOX).tobytes()
    return small[:dw * 3], small[dw * 3:]


def raytrace(args):
    with open(args.sql) as f:
        sql = f.read()
    sys.stdout.write(CSI + "2J" + CSI + "H")
    title = "\033[1mrows of one SQLite query, drawn as they arrive\033[0m"
    put(1, 1, title + caption())
    top_row = 3
    header = None
    lines = []
    w = h = dw = dh = 0
    done_rows = 0
    status = 0
    last = (0, 0.0)
    mark(None)
    for step, chunk, t in stream(sql):
        last = (step, t)
        if not chunk:
            continue
        if header is None:
            header = chunk
            parts = header.split()
            w, h = int(parts[1]), int(parts[2])
            dw = min(args.cols, w)
            dh = (h * dw // w) // 2 * 2
            status = top_row + dh // 2 + 1
            continue
        lines.append(chunk)
        while done_rows < dh // 2:
            y0 = (2 * done_rows * h) // dh
            y1 = -(-(2 * done_rows + 2) * h // dh)
            if y1 > len(lines):
                break
            a, b = band_rows(lines, w, y0, y1, dw)
            put(top_row + done_rows, 1, text_row(a, b, dw))
            done_rows += 1
        put(status, 1, "%sK\033[1;33mSQLite\033[0m  scanline %d/%d   step %s   %.1f s   " % (
            CSI, len(lines), h, fmt_steps(step), t))
        sys.stdout.flush()
    mark(1)
    put(1, 1, CSI + "2K" + title)
    data = header + b"".join(lines)
    put(status, 1, "%sK\033[1;33mSQLite\033[0m  %d scanlines of %d pixels, %s steps, %.1f s\n" % (
        CSI, h, w, fmt_steps(last[0]), last[1]))
    if args.out:
        wow.ppm_image(data).save(args.out)
        print("saved %s (%dx%d, shown here at %dx%d)" % (args.out, w, h, dw, dh))
    if args.check:
        nat = wow.native(args.check, "_start")
        print("same bytes as wasmtime: %s   sha256 %s" % ("yes" if nat == data else "NO",
                                                        hashlib.sha256(data).hexdigest()[:16]))


def video(args):
    with open(args.sql) as f:
        sql = f.read()
    with open(args.clip, "rb") as f:
        clip = f.read()
    w, h = wow.m1v_size(clip)
    total = clip.count(b"\x00\x00\x01\x00")
    fsize = w * h * 3
    sys.stdout.write(CSI + "2J" + CSI + "H")
    title = "\033[1mMPEG-1 frames decoded by one SQLite query, drawn as the rows arrive\033[0m"
    put(1, 1, title + caption())
    top_row = 3
    status = top_row + h // 2 + 1
    data = bytearray()
    last = (0, 0.0)
    frame_t = []
    mark(None)
    for step, chunk, t in stream(sql):
        last = (step, t)
        if not chunk:
            continue
        data += chunk
        frame = (len(data) - 1) // fsize
        pos = len(data) - frame * fsize
        y = pos // (w * 3) - 2
        row = data[frame * fsize + y * w * 3: frame * fsize + (y + 2) * w * 3]
        put(top_row + y // 2, 1, text_row(row[:w * 3], row[w * 3:], w))
        if pos == fsize:
            frame_t.append(t)
        put(status, 1, "%sK\033[1;33mSQLite\033[0m  frame %d/%d   step %s   %.1f s" % (
            CSI, frame + 1, total, fmt_steps(step), t))
        sys.stdout.flush()
    mark(1)
    put(1, 1, CSI + "2K" + title)
    frames = len(data) // fsize
    per = last[1] / max(frames, 1)
    put(status, 1, "%sK\033[1;33mSQLite\033[0m  %d frames, %s steps, %.1f s (%.1f s per frame)\n" % (
        CSI, frames, fmt_steps(last[0]), last[1], per))
    data = bytes(data)
    if args.check:
        nat = wow.native(args.check, "_start", stdin=clip)
        print("same bytes as wasmtime: %s   sha256 %s" % ("yes" if nat == data else "NO",
                                                        hashlib.sha256(data).hexdigest()[:16]))
    if args.mp4:
        p = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (w, h),
                            "-r", "25", "-i", "-", "-vf", "scale=%d:%d:flags=neighbor" % (w * 6, h * 6), "-pix_fmt", "yuv420p",
                            "-c:v", "libx264", "-crf", "18", args.mp4], input=data)
        if p.returncode == 0:
            print("wrote %s from the rows SQLite returned" % args.mp4)
    if args.replay:
        print("replaying the %d decoded frames at 25 fps" % frames, end="")
        sys.stdout.flush()
        time.sleep(0.8)
        for k in range(frames):
            t = time.perf_counter()
            f = data[k * fsize:(k + 1) * fsize]
            for y in range(0, h, 2):
                put(top_row + y // 2, 1, text_row(f[y * w * 3:(y + 1) * w * 3], f[(y + 1) * w * 3:(y + 2) * w * 3], w))
            sys.stdout.flush()
            time.sleep(max(0.0, 0.04 - (time.perf_counter() - t)))
        put(status + 3 if args.mp4 else status + 2, 1, "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["raytrace", "video"])
    ap.add_argument("sql")
    ap.add_argument("--clip")
    ap.add_argument("--out")
    ap.add_argument("--mp4")
    ap.add_argument("--check")
    ap.add_argument("--replay", action="store_true")
    ap.add_argument("--cols", type=int, default=128)
    args = ap.parse_args()
    if args.what == "raytrace":
        raytrace(args)
    else:
        video(args)


if __name__ == "__main__":
    main()
