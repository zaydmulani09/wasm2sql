#!/bin/sh
set -e
cd "$(dirname "$0")"
RT=$(clang --target=wasm32 -print-libgcc-file-name 2>/dev/null || true)
if [ ! -f "$RT" ]; then
  RT=$(ls /usr/lib/llvm-*/lib/clang/*/lib/wasi/libclang_rt.builtins-wasm32.a | head -1)
fi
clang --target=wasm32 -O2 -nostdlib -c softfloat.c -o softfloat.o
EX=""
for f in __adddf3 __subdf3 __muldf3 __divdf3 __addsf3 __subsf3 __mulsf3 __divsf3 __extendsfdf2 __truncdfsf2; do
  EX="$EX --export=$f"
done
wasm-ld --no-entry softfloat.o "$RT" $EX -o ../wasm2sql/softfloat.wasm
rm softfloat.o
