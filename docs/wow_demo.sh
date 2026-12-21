#!/bin/bash
cd "$(dirname "$0")/.."
type_run() {
  printf '\033[1;32m$\033[0m '
  for ((i = 0; i < ${#1}; i++)); do printf '%s' "${1:i:1}"; sleep 0.015; done
  printf '\n'
  eval "$1"
  sleep 1.5
}
note() { printf '\033[1;34m# %s\033[0m\n' "$1"; sleep 1.2; }
clear
note "1. A QR code generated inside SQLite by Nayuki's qrcodegen (C, compiled to wasm)"
type_run "wasm2sql examples/wow/qr.wasm -e run --buffer BUF --stream --output stdout -d sqlite -o qr.sql \\
    --input-text 'https://github.com/zaydmulani09/wasm2sql'"
type_run "sqlite3 < qr.sql"
type_run "sqlite3 < qr.sql | python3 examples/wow/qrdecode.py"
sleep 2
clear
note "2. A fixed point raytracer written in C, rendered by one SQLite query, one row per scanline"
type_run "wasm2sql examples/wow/raytrace.wasm -e _start --stream --output chunks -d sqlite -o rt.sql"
type_run "head -c 300 rt.sql; echo"
note "the next part of the recording is sped up 4x while the query runs, the times on screen are real"
export W2S_SPEED=4
type_run "python3 examples/wow/show.py raytrace rt.sql --out rt.png --check examples/wow/raytrace.wasm"
sleep 3
clear
note "3. Big Buck Bunny (CC BY, Blender Foundation) as MPEG-1, decoded by pl_mpeg inside SQLite"
type_run "ls -l examples/wow/clip.m1v"
type_run "wasm2sql examples/wow/mpeg.wasm -e _start --stdin-file examples/wow/clip.m1v --stream --output chunks \\
    -d sqlite -o video.sql"
note "the next part of the recording is sped up 25x while the query runs, the times on screen are real"
export W2S_SPEED=25
type_run "python3 examples/wow/show.py video video.sql --clip examples/wow/clip.m1v --check examples/wow/mpeg.wasm \\
    --mp4 video.mp4 --replay"
sleep 3
rm -f qr.sql rt.sql rt.png video.sql video.mp4
