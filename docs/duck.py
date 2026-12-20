import gzip
import sys

import duckdb

con = duckdb.connect()
con.execute(open(sys.argv[1]).read())
con.execute("CREATE TABLE files(name TEXT, data BLOB)")
con.execute("INSERT INTO files VALUES ('notes.txt.gz', ?)", [gzip.compress(b"wasm2sql ran this inflate inside DuckDB.\n" * 3)])
print("D> SELECT name, octet_length(data) AS gz_bytes, gunzip(data) AS text FROM files;")
for name, n, text in con.execute("SELECT name, octet_length(data), gunzip(data) FROM files").fetchall():
    print(name, n, "bytes")
    print(text)
