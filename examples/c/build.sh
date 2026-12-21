#!/bin/sh
set -e
cd "$(dirname "$0")"
F="-O2 -Wl,--stack-first -Wl,-z,stack-size=16384"
clang --target=wasm32 -nostdlib -O2 -Wl,--no-entry -Wl,--export=crc32 -Wl,--export=BUF -Wl,--stack-first -Wl,-z,stack-size=8192 -o crc32.wasm crc32.c
clang --target=wasm32-wasi $F -o hello.wasm hello.c
clang --target=wasm32-wasi $F -mexec-model=reactor -Wl,--export=run -Wl,--export=BUF -o lisp.wasm lisp.c
clang --target=wasm32-wasi $F -o rot13.wasm rot13.c
clang --target=wasm32-wasi $F -mllvm -enable-emscripten-sjlj -Iinclude -Wl,--allow-undefined -Wl,--export=__stack_pointer -Wl,--export-table -o longjmp.wasm longjmp.c emsjlj.c
