| program | database | steps | wall time | steps/s | SQL size |
|---|---|---:|---:|---:|---:|
| SHA-256 of 1 KiB (Rust sha2) | sqlite | 1183 | 0.06 s | 20168 | 521 KB |
| SHA-256 of 1 KiB (Rust sha2) | postgres | 1134 | 0.17 s | 6788 | 737 KB |
| SHA-256 of 1 KiB (Rust sha2) | duckdb | 1138 | 2.36 s | 482 | 396 KB |
| base64 of 768 bytes (Rust base64) | sqlite | 627 | 0.12 s | 5130 | 149 KB |
| base64 of 768 bytes (Rust base64) | postgres | 596 | 0.11 s | 5404 | 161 KB |
| base64 of 768 bytes (Rust base64) | duckdb | 627 | 0.82 s | 768 | 196 KB |
| CRC32 of 1 KiB (C) | sqlite | 1792 | 0.01 s | 128337 | 41 KB |
| CRC32 of 1 KiB (C) | postgres | 1026 | 0.01 s | 80074 | 45 KB |
| CRC32 of 1 KiB (C) | duckdb | 1791 | 0.16 s | 11379 | 29 KB |
| printf demo (C, WASI) | sqlite | 4151 | 0.16 s | 26128 | 839 KB |
| printf demo (C, WASI) | postgres | 4110 | 0.43 s | 9453 | 1604 KB |
| printf demo (C, WASI) | duckdb | 4112 | 9.84 s | 418 | 1123 KB |
| gunzip 2.4 KiB of text (Rust miniz_oxide) | sqlite | 7603 | 0.65 s | 11738 | 542 KB |
| gunzip 2.4 KiB of text (Rust miniz_oxide) | postgres | 7582 | 1.11 s | 6834 | 788 KB |
| gunzip 2.4 KiB of text (Rust miniz_oxide) | duckdb | 7582 | 12.80 s | 592 | 850 KB |
| Lisp: fib 0..9, fact 20 (C interpreter) | sqlite | 58775 | 17.82 s | 3298 | 1225 KB |
| Lisp: fib 0..9, fact 20 (C interpreter) | postgres | 55567 | 12.72 s | 4370 | 2374 KB |
| Lisp: fib 0..9, fact 20 (C interpreter) | duckdb | 59802 | 241.26 s | 248 | 1680 KB |
