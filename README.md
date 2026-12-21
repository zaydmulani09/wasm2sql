# wasm2sql

wasm2sql compiles a WebAssembly module into one plain SQL query. The query runs inside SQLite, DuckDB or Postgres with no extensions, no user defined functions and no procedural language. You can take a Rust crate or a C program, build it for wasm32, and run it in a database that does not let you install anything.

![demo](docs/demo.gif)

The recording shows a Rust function that uses the `sha2` crate turned into SQL and run by the `sqlite3` shell and by `psql` (the hash matches `sha256sum`), a C program using `printf` running inside Postgres, and a gzip blob stored in a DuckDB table being decompressed by `miniz_oxide`. There is also an [mp4 version](docs/demo.mp4).

## What it does

```
your code (Rust, C, Zig, ...) -> .wasm -> wasm2sql -> one WITH RECURSIVE query
```

The generated query is a small virtual machine written as a recursive common table expression. Each row is one machine state: a program counter, a set of registers, the linear memory as a blob, and a call stack. Each recursive step runs a whole stretch of compiled code at once. When the program returns, the final row holds the result.

It handles i32 and i64 arithmetic with exact wrapping, signed and unsigned division with traps, shifts, rotates, clz, ctz and popcnt, every load and store width, `memory.grow`, `memory.fill` and `memory.copy`, globals, `br_table`, direct and indirect calls, recursion and multi-value blocks. f32 and f64 work too, bit exact, through a soft-float library that is compiled to wasm and linked into your module. WASI `fd_write` is emulated, so a C program that calls `printf` prints into a column and its stdout comes back as rows, and `fd_read` reads stdin from a blob you pass in.

Some uses:

* hash, encode, compress or validate data inside a managed Postgres or a locked warehouse where extensions are not allowed
* run the exact same parsing or checksum code in the application and in the database
* ship a "function" as a single `.sql` file that works on SQLite, DuckDB and Postgres

It is slow compared to native code (see the benchmarks), so it fits small, important pieces of logic, not bulk number crunching.

## Things that run inside a SQL query

`examples/wow/` has three bigger C programs: a QR code generator, a raytracer and an MPEG-1 video decoder. Each one is compiled to wasm with clang, turned into one query, and run by SQLite (and Postgres where noted). Every output below came out of a database, and each one is compared byte for byte with the same `.wasm` run natively in wasmtime. [docs/wow.mp4](docs/wow.mp4) is a screen recording of all three running, under 2 minutes long, with the long waits sped up and labeled.

### A QR code

<img src="docs/wow/qr.png" width="180" alt="QR code made by SQLite">

`qr.c` calls [qrcodegen](https://github.com/nayuki/QR-Code-generator) by Project Nayuki (MIT license, vendored in `examples/wow/vendor/`) and prints the code with half block characters, one `write` per line. With `--stream` every line becomes one row:

```
$ wasm2sql examples/wow/qr.wasm -e run --buffer BUF --input-text 'https://github.com/zaydmulani09/wasm2sql' \
    --output stdout --stream -d sqlite -o qr.sql
$ sqlite3 < qr.sql
█████████████████████████████████
██ ▄▄▄▄▄ █▀ █▄  ██ ▄▄█▀█ ▄▄▄▄▄ ██
██ █   █ █ █▄█▄▀█  ▀▄▀██ █   █ ██
██ █▄▄▄█ ██▄ ▀█▀▄█ ▄▄▄ █ █▄▄▄█ ██
██▄▄▄▄▄▄▄█ █ █ █ ▀▄█▄█▄█▄▄▄▄▄▄▄██
██ ▀▀▀█▀▄█  ▄█ ▄▄ ▄▄█▀█ ▄▀▀▄  ███
██▄▄▀█ ▀▄▄▀ ▄▀▄█▀▄▄██▀█▀██▄▀█████
███▀ ▄  ▄▄▀▄█▄█▀█  ▀▀▀▀█  ▀██▀ ██
███▄  ▀▄▄ ▀ ▄▀▀█  ▄█▀▀▄▄█▀ ▄ █▀██
██  ▀█▀▄▄▄▄██ ▄▀█  ▄▀ █▄▀ ▀▄ ▀▀██
██ ▄▀ ▀▀▄ ▀▄ ▄█▀█ ▀▄▄▄▀█▀█▄▄██▄██
██▄█▄▄█▄▄█▀▄  ██ ▀▀ ▀▄ ▄▄▄ ▀▄▄▄██
██ ▄▄▄▄▄ ██▀▀█▄█▀▄▄▄▀  █▄█ ▄▄████
██ █   █ ██▀ ▀▀  ▀█▀▀   ▄▄▄ ▀▄▀██
██ █▄▄▄█ ███▄▀▄▄▀▄▀█▄▄▄▄  ▄  ▄▀██
██▄▄▄▄▄▄▄█▄▄▄█▄▄▄▄▄▄▄▄██▄▄▄█▄████
█████████████████████████████████
$ sqlite3 < qr.sql | python3 examples/wow/qrdecode.py
decoded with zxing-cpp: https://github.com/zaydmulani09/wasm2sql
```

The PNG above is drawn from those 17 rows, and the tests decode it with zxing-cpp and compare the text.

### A raytraced image

<img src="docs/wow/raytrace.png" width="640" alt="raytraced spheres rendered by SQLite">

`raytrace.c` is about 200 lines of integer only C in 16.16 fixed point: four spheres, a checkered plane, one light with shadows, specular highlights and two bounces of reflection. It writes a PPM to stdout, one `write` per scanline, so the query returns a header row followed by 180 rows of pixels. The image above is exactly what SQLite returned, converted to PNG.

```
$ wasm2sql examples/wow/raytrace.wasm -e _start --stream --output chunks -d sqlite -o rt.sql
$ python3 examples/wow/show.py raytrace rt.sql --out rt.png --check examples/wow/raytrace.wasm
```

`show.py` runs the query with Python's `sqlite3` module, draws each row in the terminal as it arrives, saves the PNG and runs the same wasm in wasmtime to compare.

### MPEG-1 video

<img src="docs/wow/video.gif" width="384" alt="Big Buck Bunny frames decoded by SQLite">

`mpeg.c` is a 90 line driver around [pl_mpeg](https://github.com/phoboslab/pl_mpeg) by Dominic Szablewski (MIT license, vendored). The clip is the first 5.3 seconds (132 frames) of [Big Buck Bunny](https://peach.blender.org/) (c) Blender Foundation, CC BY 3.0, scaled to 128x72 and encoded as MPEG-1 with I and P frames by `examples/wow/make_clip.sh`. The decoder reads the clip from stdin, and stdin is a blob inside the query. Each decoded frame is converted to RGB and written two scanlines at a time, so the query returns 36 rows per frame. The GIF above is built from the 4,752 rows SQLite returned.

```
$ wasm2sql examples/wow/mpeg.wasm -e _start --stdin-file examples/wow/clip.m1v --stream --output chunks -d sqlite -o video.sql
$ python3 examples/wow/show.py video video.sql --clip examples/wow/clip.m1v --check examples/wow/mpeg.wasm --mp4 video.mp4
```

### Measured

Same machine as the benchmarks below (shared 4 core box, SQLite 3.45.1, Postgres 16.16). `python3 examples/wow/wow.py all --db sqlite` reproduces the SQLite rows. Steps are rows of the recursive query, rows returned are rows of the final result.

| program | database | steps | rows returned | wall time |
|---|---|---:|---:|---:|
| QR code, 29x29 modules | sqlite | 127,343 | 17 | 1.12 s |
| QR code, 29x29 modules | postgres | 118,515 | 17 | 1.77 s |
| raytrace 320x180 | sqlite | 13,273,274 | 181 | 76.1 s |
| raytrace 64x36 | postgres | 429,581 | 37 | 14.0 s |
| MPEG-1, 132 frames 128x72 | sqlite | 11,126,268 | 4,752 | 812.6 s (6.2 s per frame) |
| MPEG-1, 3 frames 128x72 | postgres | 249,307 | 108 | 16.9 s (5.6 s per frame) |

These SQLite numbers were measured before the dispatch change described in the Python section below, so the step counts of the current compiler differ slightly. The same queries in the screen recording, on a quieter machine, took 67.2 s for the raytrace and 700.3 s (5.3 s per frame) for the video. Run times on this shared box moved by 10 percent or more between runs.

Postgres runs smaller inputs because it keeps every row of a recursive query until the query ends. The 3 frame decode alone wrote about 9.5 GB of temporary files, so the full clip would need hundreds of GB. SQLite only keeps the current row.

Two things made these practical:

* `--stream`. Normally the `o` column carries everything printed so far, and every step copies it. The decoder prints 3.6 MB, so that would be hopeless. With `--stream` the column holds only what the current step wrote, and the final SELECT collects the pieces from all rows.
* The memory blob is copied on every step, so its size decides the speed. pl_mpeg with wasi-libc's malloc touched 131 KB, because dlmalloc writes a footer at the end of the 64 KB pages it grabs. A small bump allocator over a static arena and a 4 KB stack keep it under 30 KB, which took a 5 frame test clip from 17.7 to 7.2 seconds per frame. The clip is read through `fd_read`, so its size does not add to the blob either.

## Python inside a SQL query

`examples/wow/python/` builds [MicroPython](https://github.com/micropython/micropython) 1.27.0 (MIT license, Damien P. George and contributors) for wasm32 with clang and wasi-libc. wasm2sql turns the whole interpreter into one 11 MB query. The Python program is passed as stdin, so it lives in a blob inside the query, and MicroPython's lexer, parser, bytecode compiler and VM all run as rows of SQLite's recursive CTE. [docs/python.mp4](docs/python.mp4) is a screen recording of the programs below running, with the long waits sped up and labeled.

```
$ cat examples/wow/python/programs/fib.py
memo = {0: 0, 1: 1}


def fib(n):
    if n not in memo:
        memo[n] = fib(n - 1) + fib(n - 2)
    return memo[n]


print([fib(i) for i in range(15)])
print("fib(80) =", fib(80))
print("fib(80) has", len(str(fib(80))), "digits")
$ wasm2sql examples/wow/python/python.wasm -e _start --readonly-data --stdin-file fib.py \
    --stream --output stdout -d sqlite -o fib.sql
wrote fib.sql: 11071107 bytes of SQL, 8761 machine states, 34 registers
$ time sqlite3 < fib.sql
[0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233, 377]
fib(80) = 23416728348467685
fib(80) has 17 digits

real	0m11.220s
```

`fib(80)` does not fit in a 31 bit small int, so that line goes through MicroPython's arbitrary precision integers. The other programs in `programs/` use classes with `__add__` and `__repr__`, f-strings with alignment, `%` and `str.format`, list, dict and set comprehensions, generators, `sorted` with a key, and `try`/`except`/`finally` with built in and user defined exceptions. One of them draws a Mandelbrot set with integer math:

```
$ python3 examples/wow/python/pyql.py run examples/wow/python/programs/mandelbrot.py --check
::::::------===============---------
:::::---=========++++*%*-*++===-----
::::-=========++++*##@   .#**+===---
:::-=======++***#%         -# *====-
::====+++#:%%%%%.            :%+====
::++++**#%-                   #++===
::                          =%*++===
::++++**#%-                   #++===
::====+++#:%%%%%.            :%+====
:::-=======++***#%         -# *====-
::::-=========++++*##@   .#**+===---
:::::---=========++++*%*-*++===-----
::::::------===============---------
sqlite: 1707438 steps in 109.3 s, 26 rows of output, 11.1 MB of SQL; wasmtime: identical; CPython: identical
```

### Measured

`python3 examples/wow/python/pyql.py bench` runs every program in `programs/` in SQLite, then runs the same `python.wasm` natively in wasmtime and the same source in CPython, and compares the bytes of stdout. All of them match both.

| program | steps | wall time | steps/s | same as wasmtime | same as CPython |
|---|---:|---:|---:|---|---|
| empty program (startup only) | 2,276 | 2.7 s | | yes | yes |
| `print(1)` | 6,034 | 2.4 s | | yes | yes |
| squares.py: `print(sum(i * i for i in range(100)))` | 35,504 | 4.2 s | 8,555 | yes | yes |
| strings.py | 113,882 | 3.9 s | 29,275 | yes | yes |
| exceptions.py | 104,221 | 4.9 s | 21,400 | yes | yes |
| comprehensions.py | 124,394 | 5.8 s | 21,633 | yes | yes |
| classes.py | 129,623 | 5.8 s | 22,233 | yes | yes |
| fib.py | 164,241 | 9.8 s | 16,708 | yes | yes |
| mandelbrot.py, 36 x 13, 16 iterations | 1,707,438 | 107.3 s | 15,917 | yes | yes |

Wall time includes about 2.7 s that SQLite spends preparing the 11 MB statement before the first step, which is why the short programs all land near 4 to 6 seconds. Startup of the interpreter itself is cheap: an empty program finishes in 2,276 steps. Most steps of the short programs go to MicroPython's parser and compiler.

### How it was made to fit

* **setjmp and longjmp.** MicroPython raises Python exceptions with `nlr_push`/`nlr_jump`, which on wasm means `setjmp` and `longjmp`. The C files are compiled with `-mllvm -enable-emscripten-sjlj`, which makes LLVM route calls that may longjmp through imported `invoke_*` functions and turn `longjmp` into an `emscripten_longjmp` import. wasm2sql now implements those imports itself: an `invoke_*` call records how deep the call stack is in a new `jt` column, and `emscripten_longjmp` cuts the call stack back to that depth, restores the C stack pointer and resumes after the `invoke`, exactly like the JavaScript glue that Emscripten ships. The small runtime the lowered code expects (`saveSetjmp`, `testSetjmp`, `setThrew`) is in `examples/c/emsjlj.c`, and `examples/c/longjmp.c` is a calculator that recovers from parse errors with `longjmp`, tested in all three databases.
* **Read-only data stays out of the rows.** Every step copies the memory blob, so its size sets the speed. `--readonly-data` treats the lowest data segment (`.rodata` when linked without `--stack-first`) and everything below it as constant: it moves into a separate CTE that is never copied, loads from it pick the right source with one `CASE`, loads from constant addresses inside it are folded at compile time, and writes to it trap. For MicroPython this removes 16 KB (its qstr tables and type objects) from the 33 KB the rows carried, and took fib.py from 26.0 s to 10.5 s.
* **Query preparation.** At first SQLite needed 11.7 s just to prepare the query. Almost all of it went into SQLite deduplicating constants: every `CASE pc WHEN 4711` compares its constant with every constant seen so far. The SQLite dispatch now numbers the arms relative to the start of each group (`CASE pc - 4700 WHEN 11`), splits each group in two with one `CASE WHEN pc - lo < k`, and uses 100 groups instead of 400. That brought preparation down to 2.7 s. The SQLite rows in the benchmark table below were measured again after this change: the small programs got 20 to 30 percent faster, and the Lisp interpreter measured 18.8 s against 16.8 s before, which is within the run to run noise of this shared machine.
* **A small port.** `main.c` reads the program from stdin, puts the GC heap right after it, and runs it with no REPL and no banner. The configuration is MicroPython's minimum ROM level plus the features the examples use (f-strings, sets, slices, properties, unicode strings, big integers). `malloc` is only used by the setjmp runtime and is served from the GC heap.

### Limits

* The garbage collector never runs. A collection has to find every live pointer, and in wasm some of them only exist in function locals that C cannot scan. So `gc_collect` does nothing, the 256 KB heap is only reused through MicroPython's explicit frees, and a program that allocates more than that in total gets `MemoryError`. Garbage also makes the query slower, because the heap is part of the memory copied on every step: an earlier version of the Mandelbrot that built each row with `+=` and updated `zr, zi` through a tuple left about 50 KB of garbage and took 358 s instead of 107 s.
* The C stack is 12 KB, which allows about 90 nested Python calls; deeper recursion raises `RuntimeError: maximum recursion depth exceeded`.
* No floats. The build uses `MICROPY_FLOAT_IMPL_NONE`, so `3 / 2` raises `TypeError`; `//` works.
* MicroPython is not CPython: dicts do not keep insertion order and some error messages differ, so the example programs avoid relying on those.
* Only SQLite runs it. The Postgres query is one 19 MB expression tree: planning it and running three steps took 28 s and 5.7 GB of memory, and running `print(1)` to the end ran the 16 GB machine out of memory. DuckDB passed 6 GB within 12 seconds of planning, and I stopped it there.
* The native check in wasmtime implements the same `invoke_*` and `emscripten_longjmp` imports in Python (`examples/wow/python/native.py`), the way Emscripten does in JavaScript.

`examples/wow/python/gen.sh` downloads the MicroPython release tarball, checks its SHA-256, regenerates the vendored `micropython_embed/` tree with MicroPython's own `ports/embed` generator and removes the files this build does not use. `build.sh` compiles it.

## Quick start

Requirements: Python 3.9 or newer. Nothing else is needed to compile. To run queries you need the database you target (the `sqlite3` module in Python is enough for SQLite, `duckdb` and `psycopg` for the others).

```
git clone https://github.com/zaydmulani09/wasm2sql
cd wasm2sql
pip install -e .
```

Compile a function to a query and run it with the `sqlite3` shell:

```
$ wasm2sql examples/wasm/fib.wasm --export fib --args 40 --dialect sqlite -o fib.sql
wrote fib.sql: 14695 bytes of SQL, 6 machine states, 8 registers
$ sqlite3 < fib.sql
102334155
```

Or let wasm2sql compile and run it in one go:

```
$ wasm2sql run examples/wasm/crc32.wasm --export crc32 --buffer BUF --input-text hello --output int --db sqlite --stats
907060870
sqlite: 772 steps in 0.005s (165019 steps/s), compile 0.004s, 32436 bytes of SQL
```

Options that matter most:

| option | meaning |
|---|---|
| `--export NAME` | the exported function to call |
| `--dialect sqlite\|duckdb\|postgres` | target database for the generated file |
| `--args 1 2 3` | integer arguments baked into the query |
| `--buffer BUF` | address (a number or the name of an exported global) where an input blob is copied before the call; the function is then called with `(ptr, len)` or `(len)` |
| `--input-text`, `--input-file` | the input placed in the buffer |
| `--output int\|stdout\|chunks\|text\|blob\|hex` | what the final SELECT returns (`chunks` needs `--stream`: one row per write, with its step number) |
| `--stream` | keep only the bytes written during each step in the row, so programs that print a lot stay fast (SQLite and Postgres) |
| `--stdin-text`, `--stdin-file` | bytes the program reads from stdin through WASI `fd_read` |
| `--function NAME` | wrap the query as a Postgres `LANGUAGE sql` function, a DuckDB macro, or a SQLite view |
| `--no-bounds-checks` | skip memory bounds checks (faster, not safe) |
| `--readonly-data` | keep the lowest data segment and everything below it out of the per-row memory; writes there trap |
| `--max-steps N` | stop after N steps |

## Examples

All of these are in `examples/`. The `.wasm` files are committed, and `examples/build.sh` rebuilds them from source (Rust with the `wasm32-unknown-unknown` target, clang with the wasm32 target and wasi-libc).

### A Rust crate as a Postgres function

```
$ wasm2sql examples/wasm/sha256.wasm -e sha256_hex --buffer BUF --input text --output text \
    -d postgres --function sha256 -o sha256.sql
$ psql -f sha256.sql
$ psql -c "SELECT word, sha256(word) FROM (VALUES ('apple'), ('banana')) t(word);"
  word  |                              sha256
--------+------------------------------------------------------------------
 apple  | 3a7bd3e2360a3d29eea436fcfb7e44c735d117c42d1c1835420b6b9942dd4f1b
 banana | b493d48364afe44d11c0165cf470a4164d1e2609911ef998be868d46ade3de4e
$ printf apple | sha256sum
3a7bd3e2360a3d29eea436fcfb7e44c735d117c42d1c1835420b6b9942dd4f1b  -
```

The Rust side is an ordinary `no_std` crate (`examples/rust/sha256/src/lib.rs`):

```rust
#[no_mangle]
pub extern "C" fn sha256_hex(len: usize) -> usize {
    let buf = unsafe { &mut *core::ptr::addr_of_mut!(BUF) };
    let digest = Sha256::digest(&buf[..len]);
    ...
}
```

### C with printf inside Postgres

```
$ wasm2sql examples/wasm/hello.wasm -e _start -d postgres -o hello.sql
wrote hello.sql: 2227882 bytes of SQL, 721 machine states, 52 registers
$ psql -X -q -t -f hello.sql
 Hello from C, compiled to WebAssembly, running as one SQL query.
 Primes below 60: 2 3 5 7 11 13 17 19 23 29 31 37 41 43 47 53 59
  4! = 24
  8! = 40320
 12! = 479001600
 16! = 20922789888000
 20! = 2432902008176640000
 left    |   right|0xbeef|ok
 sqrt(2) ~ 1.414213562373, pi ~ 3.14159, 0.333333, 6.022141e+23
```

This is the real wasi-libc `printf` (musl), not a stub, including its floating point formatting. Each line of stdout is one row.

### Decompressing gzip blobs stored in a table

`--function` on SQLite creates a view that runs the program once per row of an arguments table:

```
$ wasm2sql examples/wasm/inflate.wasm -e gunzip --buffer BUF -d sqlite --function gunzip -o gunzip.sql
$ sqlite3 files.db < gunzip.sql
$ sqlite3 files.db "INSERT INTO gunzip_args(input) VALUES (readfile('notes.txt.gz')); SELECT output FROM gunzip;"
```

On DuckDB the same flag creates a macro, so `SELECT name, gunzip(data) FROM files` works directly. The inflate code is the `miniz_oxide` crate.

### A Lisp interpreter written in C

```
$ wasm2sql run examples/wasm/lisp.wasm -e run --buffer BUF --output stdout --db sqlite \
    --input-text "(define (sq x) (* x x)) (list (sq 12) (sq 99))"
=> (144 9801)
```

`examples/c/lisp.c` is a small interpreter with closures, `define`, `let`, `cond` and recursion. Running `examples/c/demo.lisp` (recursive Fibonacci for 0 to 9 and factorial of 20) takes about 59,000 steps.

A short generated query you can read in full is in `examples/sql/fact_postgres.sql`.

## Playground

`playground/` is a static page that runs the whole thing in a browser. Pick one of the bundled modules (SHA-256, base64, CRC-32, the printf program, the Lisp interpreter, gunzip, Fibonacci) or upload your own `.wasm`, choose the export and its input, and press Compile. The compiler from this repository runs unchanged in Python through Pyodide, and the generated SQL shows up with its size, line count, machine states and registers. Run executes the query in the official SQLite WebAssembly build and shows the result, the number of steps and the time, next to the same module run by the browser's own WebAssembly engine, so you can see that both agree.

There is no server and no build step. Serve the folder with any static file server and open it:

```
cd playground
python3 -m http.server 8000
```

Pyodide is loaded from jsDelivr. SQLite is vendored in `playground/vendor/sqlite`. The page uses one module worker for both engines, so a long query never freezes the page, and Stop cancels it. `node playground/build.mjs` copies the compiler sources and the example modules into the folder; run it after changing the compiler (a test fails when the copies are stale). `vercel.json` deploys the folder as a static site.

Tests:

```
cd playground
npm install
npm test
```

`test/compile.test.mjs` loads the compiler with the `pyodide` npm package and SQLite with `@sqlite.org/sqlite-wasm` in Node, and checks that every bundled example gives the same result in SQLite as in native WebAssembly (and as Node's `crypto` and `zlib` where that applies), plus i64 arguments, traps and error messages. `test/dom.test.mjs` loads the page itself in jsdom with the real worker, clicks Compile and Run for each example and checks the verdict. `npm run e2e` drives Chromium through Playwright, does the same for every example and saves screenshots to `playground/screenshots`.

## How it works

The generated query has this shape:

```sql
WITH RECURSIVE s(pc, n, cs, m, ml, o, g0, r0, r1, ...) AS (
  SELECT <entry state>
  UNION ALL
  SELECT <next pc>, n + 1, <next call stack>, <next memory>, ..., <next r0>, ...
  FROM s WHERE pc >= 0
)
SELECT r0 FROM s WHERE pc < 0;
```

`pc` says which piece of code runs next, `n` counts steps, `cs` is the call stack, `m` is linear memory, `ml` is how much of memory exists so far, `o` collects stdout, `g*` are mutable globals and `r*` are registers. When the program returns to the top level, `pc` becomes -1 and the recursion stops.

**The operand stack disappears at compile time.** WebAssembly is a stack machine, but the stack depth at every instruction is fixed, so the compiler simulates the stack symbolically. A function's locals become registers `r0..`, and stack slot `d` becomes register `nlocals + d`. Instructions turn into nested SQL expressions over the registers of the previous row, so `local.get 0; local.get 1; i32.add; local.set 2` becomes `r2 = ((r0 + r1) & 4294967295)` with no intermediate state.

**Many instructions run per step.** A step is a whole stretch of straight-line code. A conditional branch does not end the step: the step keeps going and every register it writes gets a `CASE` that picks the value for the path actually taken, so loops with early exits often take one step per iteration. Branches to a join point can also continue into the code after the join, and backward branches can unroll a loop a few times. A step ends at calls, returns and computed jumps, or when the expressions would get too large. The size limits differ per database, because SQLite 3.45 and older allow only about 100 levels of parser nesting while Postgres allows much deeper expressions.

**Dispatch.** Each column of the recursive SELECT is a `CASE` on `pc` that only lists the code pieces that write it. Postgres and DuckDB get a balanced binary tree of `CASE WHEN pc < k`, so a lookup is a handful of comparisons. SQLite gets a list of `UNION ALL` recursive SELECTs, each covering a small range of `pc` with a flat `CASE`, which keeps nesting shallow.

**Calls.** A call pushes the caller's live registers (from a liveness analysis) and the return address onto `cs`, puts the arguments in `r0..`, and jumps to the callee. Locals that the callee cannot touch stay in their registers. The return reads the address from the top of `cs`, and the code after the call restores what it saved and pops the frame. `cs` is a JSON array in SQLite, a `bigint[]` in Postgres and a `LIST` in DuckDB. Indirect calls check the table slot and the function type and trap on a mismatch.

**Memory is a blob stored backwards.** Byte `a` of linear memory lives at position `length - a` of the blob. A little endian load of `n` bytes is then one contiguous slice whose bytes are already in big endian order, so in SQLite a 32 bit load is

```sql
json_extract('0x0' || hex(substr(m, -(addr + 4), 4)), '$')
```

which reads the hex digits as a number using JSON5 hex literals, with no per-byte work. A 64 bit load is two 32 bit reads joined with a shift, because newer SQLite versions (3.55, for example) return a hex literal above 2^63 as a float instead of wrapping it like 3.45 does. A store rebuilds the blob from three slices: the part above the written bytes, the new bytes, and the part below. Memory is also lazy: the blob only covers addresses up to the highest byte ever written, and anything above reads as zero, so a program that touches 20 KB of a 1 MB memory carries 20 KB per row. Postgres uses `bytea` with `substring` and `overlay`, DuckDB uses `BLOB` slices. Within one step the compiler forwards stored values straight to later loads of the same address and skips loads past stores that cannot overlap.

**i64 per database.** All integers are stored in 64 bit columns. i32 values are kept unsigned in `[0, 2^32)` and masked after each operation. i64 values are stored as signed 64 bit integers, which needs care because SQLite turns an overflowing addition into a float and Postgres and DuckDB raise an error:

* SQLite: addition and subtraction work on 32 bit halves and recombine with `<<`, which wraps. Multiplication splits into 32 and 16 bit pieces. Unsigned division and remainder are built from signed division of the low 63 bits plus a correction step.
* Postgres: addition and subtraction use the same halves trick (Postgres shifts wrap), multiplication and unsigned division go through `numeric` and wrap back.
* DuckDB: arithmetic goes through `HUGEINT` and wraps back to `BIGINT`. Left shifts of negative numbers raise errors in DuckDB, so those are computed with multiplication.

Constant expressions are folded at compile time. `clz`, `ctz` and `popcnt` use bit strings in Postgres and DuckDB and sums of comparisons in SQLite.

**Floats.** Native `REAL`, `float8` and `DOUBLE` do not follow WebAssembly rules (SQLite cannot store NaN, Postgres raises an error on overflow, and all three compare NaN differently), so floats are kept as their raw bits in integer registers. Loads, stores, `abs`, `neg`, `copysign` and the `reinterpret` instructions are plain bit operations. Everything else becomes a call into a small soft-float library: addition, subtraction, multiplication and division come from LLVM's compiler-rt, and comparisons, `min`, `max`, `sqrt`, rounding and all conversions are written in integer C in `softfloat/softfloat.c`. The library is compiled to wasm once (`softfloat/build.sh`), shipped as `wasm2sql/softfloat.wasm`, and the compiler appends the functions a module needs and rewrites the float instructions into calls. Results are correctly rounded and bit exact. A float operation costs a function call, so float heavy code is slower than integer code.

**Traps.** Memory bounds, division by zero, integer overflow, failed indirect calls and `unreachable` raise an error from inside the query. The error message contains `wasm trap: ...` (SQLite through a deliberately invalid JSON path, Postgres through a failed cast, DuckDB through `error()`). Trap conditions are checked in the `pc` column, which is evaluated first, so a trap fires before any other column is computed.

**WASI.** `fd_write` is compiled from a small built-in function that appends the bytes of each iovec to `o`. With `--stream`, `o` is reset at the start of every step, so each row holds only the bytes written during that step, and the final SELECT concatenates them in step order (or returns them as rows with `--output chunks`). `fd_read` reads from the blob given with `--stdin-text` or `--stdin-file`. That blob lives in a separate, non recursive CTE, so it is not part of the memory each step copies, and an `ip` column remembers how much has been read. `proc_exit`, `fd_close`, `fd_seek`, `fd_fdstat_get`, `args_*`, `environ_*`, `clock_time_get` and `random_get` have simple stand-ins. Other imports are rejected at compile time with a clear message.

## Benchmarks

Measured on a 4 core Linux machine with SQLite 3.45.1 (Python `sqlite3`), Postgres 16.16 and DuckDB 2.0.1 (one thread). Wall time is the full query, including parsing and planning, and does not include compiling the wasm (a fraction of a second for all of these). A step is one row of the recursive query. Run `python bench/bench.py` to reproduce. The machine was shared with other work, so expect differences of 10 to 20 percent between runs. The SQLite rows are from a later run than the Postgres and DuckDB rows, after the SQLite dispatch change described in the Python section.

| program | database | steps | wall time | steps/s | SQL size |
|---|---|---:|---:|---:|---:|
| SHA-256 of 1 KiB (Rust sha2) | sqlite | 1989 | 0.05 s | 37739 | 472 KB |
| SHA-256 of 1 KiB (Rust sha2) | postgres | 1134 | 0.21 s | 5512 | 737 KB |
| SHA-256 of 1 KiB (Rust sha2) | duckdb | 1138 | 2.11 s | 539 | 396 KB |
| base64 of 768 bytes (Rust base64) | sqlite | 852 | 0.08 s | 10641 | 145 KB |
| base64 of 768 bytes (Rust base64) | postgres | 596 | 0.13 s | 4627 | 161 KB |
| base64 of 768 bytes (Rust base64) | duckdb | 627 | 1.18 s | 530 | 196 KB |
| CRC32 of 1 KiB (C) | sqlite | 1792 | 0.01 s | 220956 | 30 KB |
| CRC32 of 1 KiB (C) | postgres | 1026 | 0.01 s | 73599 | 45 KB |
| CRC32 of 1 KiB (C) | duckdb | 1791 | 0.17 s | 10802 | 29 KB |
| printf demo (C, WASI) | sqlite | 6129 | 0.21 s | 29282 | 1190 KB |
| printf demo (C, WASI) | postgres | 5770 | 0.68 s | 8541 | 2175 KB |
| printf demo (C, WASI) | duckdb | 5787 | 20.88 s | 277 | 1561 KB |
| gunzip 2.4 KiB of text (Rust miniz_oxide) | sqlite | 7783 | 0.61 s | 12675 | 508 KB |
| gunzip 2.4 KiB of text (Rust miniz_oxide) | postgres | 7582 | 1.28 s | 5940 | 788 KB |
| gunzip 2.4 KiB of text (Rust miniz_oxide) | duckdb | 7582 | 16.19 s | 468 | 850 KB |
| Lisp: fib 0..9, fact 20 (C interpreter) | sqlite | 61587 | 18.80 s | 3276 | 1544 KB |
| Lisp: fib 0..9, fact 20 (C interpreter) | postgres | 55567 | 11.36 s | 4893 | 2941 KB |
| Lisp: fib 0..9, fact 20 (C interpreter) | duckdb | 59802 | 304.14 s | 197 | 2115 KB |

Some things these numbers show:

* SQLite is the fastest for most programs. Its per step cost is low and mostly depends on how much memory the program has touched, because every step copies the memory blob into the next row.
* Postgres does a similar amount of work per step but spends more time planning large queries.
* DuckDB spends seconds planning large queries and its cost per step grows with the size of the query, so long running programs are slow there. Small functions like CRC32 are fine.
* The Lisp interpreter is slow everywhere because it touches about 80 KB of memory and executes 750,000 wasm instructions, about 13 per step. In DuckDB it takes 5 minutes.

## What is supported and what is not

Supported:

* all i32 and i64 instructions, including sign extension operators
* loads and stores of every width, `memory.size`, `memory.grow`, `memory.fill`, `memory.copy`, `memory.init`
* `block`, `loop`, `if`, `br`, `br_if`, `br_table`, `return`, `unreachable`, `select`, multi-value blocks and functions
* direct calls, recursion, `call_indirect` through tables with type checks
* mutable and immutable globals, data segments, a start function
* all f32 and f64 instructions, including the saturating truncations, through the soft-float library
* WASI output through `fd_write`, plus `proc_exit` and a few stand-ins
* `setjmp`/`longjmp` in C compiled with `-mllvm -enable-emscripten-sjlj` (the `invoke_*` and `emscripten_longjmp` imports)
* modules from Rust (`wasm32-unknown-unknown`), C (clang, with or without wasi-libc) and anything else that produces plain wasm32

Not supported:

* NaN payloads: a NaN result is always a NaN, but its payload bits can differ from what a native engine produces (WebAssembly allows this)
* SIMD, threads and atomics, exceptions, tail calls, `memory64`, multiple memories
* table instructions (`table.get`, `table.set`, `table.grow` and friends) and reference types beyond plain function tables
* imports other than the WASI functions and the setjmp imports listed above
* `data.drop` is accepted but does not stop a later `memory.init` from reading the segment

Practical limits:

* Every step copies the touched part of memory into the next row, so performance depends heavily on memory footprint. Link with a small stack placed at the bottom of memory (`-zstack-size=16384 --stack-first`, see `examples/rust/.cargo/config.toml`) and avoid allocators that grab memory above the initial pages.
* Postgres keeps every row of a recursive query until the query ends, so a long run with a large memory uses a lot of temporary disk space. DuckDB keeps only the latest row (the query uses `USING KEY`), which is also why `--stream` is not available there.
* Large programs produce large SQL. The printf example is between 1.4 and 2.2 MB of SQL (depending on the database) for 100 KB of wasm.
* There is no step limit by default. An infinite loop in the program is an infinite query unless you pass `--max-steps`.

## Testing

`tests/run_tests.py` compiles test modules and compares every exported function against wasmtime on random and edge case inputs, in every database:

* one export per operator and per operator with a constant operand, for all i32 and i64 operators (793 functions)
* every f32 and f64 instruction on random values plus zeros, infinities, NaNs, subnormals and rounding edge cases (68 functions)
* memory: every load and store width, offsets, out of bounds traps, `memory.grow`, `fill` and `copy`
* control flow: `br_table`, nested loops, early returns, indirect calls with type mismatches, mutual recursion, deep recursion, multi-value calls, globals
* random programs from a small fuzzer (`tests/fuzz.py`) that mixes arithmetic, loads and stores, branches, loops and calls

`tests/test_programs.py` runs the real programs (SHA-256, base64, CRC32, printf, the Lisp interpreter, gunzip on blobs stored in a table, and a rot13 filter that reads stdin) in each database and compares the output with Python's `hashlib`, `base64`, `zlib`, `gzip` and with wasmtime, with and without `--stream`.

`tests/test_wow.py` runs the QR generator on three texts (including non ASCII) and decodes the result with zxing-cpp, renders a 64x36 version of the raytracer, decodes a 3 frame MPEG-1 clip, and runs every Python program in `examples/wow/python/programs/`, and checks each against wasmtime byte for byte (and the Python ones against CPython). Set `WASM2SQL_SKIP_LONG=1` to skip the two minute Mandelbrot.

```
python tests/run_tests.py --db sqlite,postgres,duckdb --fuzz 20
python tests/test_programs.py --db sqlite,postgres,duckdb
python tests/test_wow.py --db sqlite,postgres --video-db sqlite
```

Postgres is reached through the connection string in `WASM2SQL_PG` (for example `host=/tmp user=postgres`). The CI workflow runs both suites against all three databases.

## Prior art

* **sql.js and PGlite** go the other way: they compile SQLite or Postgres to WebAssembly so the database runs in a browser.
* **WebAssembly extensions for Postgres** (for example wasmer-postgres and similar projects built on pgrx) run wasm inside Postgres through a native extension. They are much faster, but you have to be allowed to install the extension, which managed services usually do not allow.
* **Procedural languages** such as PL/Rust, PL/v8 and PL/Python need to be installed too.
* **Programs written directly in SQL.** People have used recursive CTEs to draw the Mandelbrot set (an example in the SQLite documentation), solve sudoku, and run a small GPT model ("GPT in 500 lines of SQL" on explainextended.com). DuckDB has been used for raycasting and DOOM style rendering experiments. Those are written by hand for one program each. wasm2sql generates the SQL from an existing compiler's output, so any program in a language that targets wasm can run.

I did not find another compiler from WebAssembly to SQL.

## License

MIT, see [LICENSE](LICENSE).
