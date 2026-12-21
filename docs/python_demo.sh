#!/bin/bash
cd "$(dirname "$0")/.."
P=examples/wow/python
type_run() {
  printf '\033[1;32m$\033[0m '
  for ((i = 0; i < ${#1}; i++)); do printf '%s' "${1:i:1}"; sleep 0.012; done
  printf '\n'
  eval "$1"
  sleep 1.5
}
note() { printf '\033[1;34m# %s\033[0m\n' "$1"; sleep 1.2; }
speed() { printf '\033]2;w2s-speed %s\007' "$1"; }
clear
note "MicroPython 1.27 (MIT), built for wasm32 with clang and wasi-libc"
type_run "ls -l $P/python.wasm"
type_run "cat $P/programs/fib.py"
note "compile the interpreter and the Python file into one SQL query"
type_run "wasm2sql $P/python.wasm -e _start --readonly-data --stdin-file $P/programs/fib.py \\
    --stream --output stdout -d sqlite -o fib.sql"
type_run "head -c 330 fib.sql; echo"
note "run it with the plain sqlite3 shell (sped up 3x while it runs, the time printed is real)"
speed 3
type_run "time sqlite3 < fib.sql"
speed 1
sleep 1.5
clear
note "more programs: each one is checked against the same wasm in wasmtime and against CPython"
export W2S_SPEED=3
type_run "python3 $P/pyql.py show $P/programs/classes.py"
sleep 1
clear
type_run "python3 $P/pyql.py show $P/programs/exceptions.py"
sleep 1
clear
type_run "python3 $P/pyql.py show $P/programs/strings.py"
sleep 1.5
clear
note "an ASCII Mandelbrot in integer Python, about 1.7 million steps of the recursive query"
export W2S_SPEED=12
type_run "python3 $P/pyql.py show $P/programs/mandelbrot.py"
sleep 3
rm -f fib.sql
