#!/bin/sh
set -e
cd "$(dirname "$0")"
F="-O2 -DNDEBUG -mbulk-memory -Wl,--stack-first -Wl,-z,stack-size=4096"
clang --target=wasm32-wasi $F -mexec-model=reactor -Wl,--export=run -Wl,--export=BUF -o qr.wasm qr.c vendor/qrcodegen.c
clang --target=wasm32-wasi $F -DW=320 -DH=180 -o raytrace.wasm raytrace.c
clang --target=wasm32-wasi $F -DW=64 -DH=36 -o raytrace_small.wasm raytrace.c
clang --target=wasm32-wasi $F -o mpeg.wasm mpeg.c
