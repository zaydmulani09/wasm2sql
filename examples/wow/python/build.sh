#!/bin/sh
set -e
cd "$(dirname "$0")"
OPT="${OPT:--O2}"
HEAP="${HEAP:-262144}"
STACK="${STACK:-12288}"
MEM="${MEM:-393216}"
OUT="${OUT:-python.wasm}"
CF="--target=wasm32-wasi $OPT -DNDEBUG -mbulk-memory -mllvm -enable-emscripten-sjlj -I../../c/include -I. -Imicropython_embed -Imicropython_embed/port -DHEAP_SIZE=$HEAP -DSTACK_SIZE=$STACK -fno-common -Wno-unused-command-line-argument"
OBJ=$(mktemp -d)
for f in micropython_embed/py/*.c main.c alloc.c ../../c/emsjlj.c; do
    o="$OBJ/$(basename "$f" .c).o"
    echo "clang $CF -c $f -o $o"
done | xargs -P 2 -I{} sh -c '{}'
clang --target=wasm32-wasi $OPT -Wl,-z,stack-size=$STACK -Wl,--initial-memory=$MEM -Wl,--max-memory=$MEM \
    -Wl,--allow-undefined -Wl,--gc-sections -Wl,--strip-debug -Wl,--export-table -Wl,--export=__stack_pointer -o "$OUT" "$OBJ"/*.o
rm -rf "$OBJ"
ls -l "$OUT"
