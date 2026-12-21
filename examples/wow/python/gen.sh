#!/bin/sh
set -e
cd "$(dirname "$0")"
VER=1.27.0
SUM=9874b20646c3bbe81d524f779a16875e5d088b7065e175ffd2aa2a02f50573c9
TMP=$(mktemp -d)
curl -sSL -o "$TMP/mp.tar.xz" "https://github.com/micropython/micropython/releases/download/v$VER/micropython-$VER.tar.xz"
echo "$SUM  $TMP/mp.tar.xz" | sha256sum -c -
tar -C "$TMP" -xJf "$TMP/mp.tar.xz"
rm -rf micropython_embed
make -f Makefile.embed MICROPYTHON_TOP="$TMP/micropython-$VER" BUILD="$TMP/build-embed"
cp "$TMP/micropython-$VER/LICENSE" micropython_embed/LICENSE
cd micropython_embed
rm -f py/asm*.c py/emitn*.c py/emitinline*.c py/nlraarch64.c py/nlrmips.c py/nlrpowerpc.c py/nlrrv32.c py/nlrrv64.c \
    py/nlrthumb.c py/nlrx64.c py/nlrx86.c py/nlrxtensa.c port/embed_util.c port/mphalport.c port/micropython_embed.h \
    shared/runtime/gchelper_generic.c
cd ..
rm -rf "$TMP"
