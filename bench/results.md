| program | database | steps | wall time | steps/s | SQL size |
|---|---|---:|---:|---:|---:|
| SHA-256 of 1 KiB (Rust sha2) | sqlite | 1183 | 0.06 s | 18730 | 521 KB |
| SHA-256 of 1 KiB (Rust sha2) | postgres | 1134 | 0.21 s | 5512 | 737 KB |
| SHA-256 of 1 KiB (Rust sha2) | duckdb | 1138 | 2.11 s | 539 | 396 KB |
| base64 of 768 bytes (Rust base64) | sqlite | 627 | 0.11 s | 5493 | 149 KB |
| base64 of 768 bytes (Rust base64) | postgres | 596 | 0.13 s | 4627 | 161 KB |
| base64 of 768 bytes (Rust base64) | duckdb | 627 | 1.18 s | 530 | 196 KB |
| CRC32 of 1 KiB (C) | sqlite | 1792 | 0.02 s | 119088 | 41 KB |
| CRC32 of 1 KiB (C) | postgres | 1026 | 0.01 s | 73599 | 45 KB |
| CRC32 of 1 KiB (C) | duckdb | 1791 | 0.17 s | 10802 | 29 KB |
| printf demo (C, WASI) | sqlite | 5867 | 0.29 s | 20195 | 1346 KB |
| printf demo (C, WASI) | postgres | 5770 | 0.68 s | 8541 | 2175 KB |
| printf demo (C, WASI) | duckdb | 5787 | 20.88 s | 277 | 1561 KB |
| gunzip 2.4 KiB of text (Rust miniz_oxide) | sqlite | 7603 | 0.85 s | 8911 | 542 KB |
| gunzip 2.4 KiB of text (Rust miniz_oxide) | postgres | 7582 | 1.28 s | 5940 | 788 KB |
| gunzip 2.4 KiB of text (Rust miniz_oxide) | duckdb | 7582 | 16.19 s | 468 | 850 KB |
| Lisp: fib 0..9, fact 20 (C interpreter) | sqlite | 58775 | 16.80 s | 3499 | 1731 KB |
| Lisp: fib 0..9, fact 20 (C interpreter) | postgres | 55567 | 11.36 s | 4893 | 2941 KB |
| Lisp: fib 0..9, fact 20 (C interpreter) | duckdb | 59802 | 304.14 s | 197 | 2115 KB |
