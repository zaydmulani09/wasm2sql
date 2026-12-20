#!/bin/bash
cd "$(dirname "$0")/.."
export PGHOST=${PGHOST:-/tmp} PGUSER=${PGUSER:-postgres}
WORK=$(mktemp -d)
type_run() {
  printf '\033[1;32m$\033[0m '
  for ((i = 0; i < ${#1}; i++)); do printf '%s' "${1:i:1}"; sleep 0.02; done
  printf '\n'
  eval "$1"
  sleep 1.2
}
note() { printf '\033[1;34m# %s\033[0m\n' "$1"; sleep 0.8; }
note "A Rust function using the sha2 crate, compiled to wasm32"
type_run "sed -n '13,18p' examples/rust/sha256/src/lib.rs"
type_run "wasm2sql examples/wasm/sha256.wasm -e sha256_hex --buffer BUF --input-text 'hello database' -d sqlite -o $WORK/sha.sql"
type_run "head -c 240 $WORK/sha.sql; echo ..."
type_run "sqlite3 < $WORK/sha.sql"
type_run "printf 'hello database' | sha256sum"
note "Same Rust code as one Postgres query"
type_run "wasm2sql examples/wasm/sha256.wasm -e sha256_hex --buffer BUF --input-text 'hello database' -d postgres -o $WORK/sha_pg.sql"
type_run "psql -X -q -t -f $WORK/sha_pg.sql"
note "A C program using printf, running inside Postgres"
type_run "wasm2sql examples/wasm/hello.wasm -e _start -d postgres -o $WORK/hello.sql"
type_run "psql -X -q -t -f $WORK/hello.sql"
note "A gzip blob stored in a DuckDB table, decompressed by Rust miniz_oxide"
type_run "wasm2sql examples/wasm/inflate.wasm -e gunzip --buffer BUF -d duckdb --function gunzip -o $WORK/gunzip.sql"
type_run "python3 docs/duck.py $WORK/gunzip.sql"
rm -rf "$WORK"
