#!/bin/sh
set -e
cd "$(dirname "$0")"
mkdir -p wasm
(cd rust && cargo build --release)
cp rust/target/wasm32-unknown-unknown/release/sha256.wasm wasm/sha256.wasm
cp rust/target/wasm32-unknown-unknown/release/base64enc.wasm wasm/base64.wasm
cp rust/target/wasm32-unknown-unknown/release/inflate.wasm wasm/inflate.wasm
c/build.sh
cp c/crc32.wasm c/hello.wasm c/lisp.wasm c/rot13.wasm c/longjmp.wasm wasm/
wow/build.sh
