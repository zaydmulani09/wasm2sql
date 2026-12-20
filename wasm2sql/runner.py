import os
import shutil
import subprocess
import time


class DBError(Exception):
    pass


def pg_dsn():
    return os.environ.get("WASM2SQL_PG", "")


class SQLiteDB:
    name = "sqlite"

    def __init__(self):
        import sqlite3
        self.conn = sqlite3.connect(":memory:")

    def query(self, sql):
        try:
            cur = self.conn.execute(sql)
            cols = [c[0] for c in cur.description] if cur.description else []
            return cols, cur.fetchall()
        except Exception as e:
            raise DBError(str(e))

    def close(self):
        self.conn.close()


class DuckDBDB:
    name = "duckdb"

    def __init__(self):
        import duckdb
        self.conn = duckdb.connect()
        self.conn.execute("SET threads TO 1")

    def query(self, sql):
        try:
            cur = self.conn.execute(sql)
            cols = [c[0] for c in cur.description] if cur.description else []
            return cols, cur.fetchall()
        except Exception as e:
            raise DBError(str(e))

    def close(self):
        self.conn.close()


class PostgresDB:
    name = "postgres"

    def __init__(self, dsn=None):
        self.dsn = dsn if dsn is not None else pg_dsn()
        try:
            import psycopg
            self.conn = psycopg.connect(self.dsn, autocommit=True)
            self.conn.execute("SET work_mem = '256MB'")
            self.mode = "psycopg"
        except ImportError:
            if not shutil.which("psql"):
                raise DBError("postgres needs the psycopg package or the psql client")
            self.mode = "psql"

    def query(self, sql):
        if self.mode == "psycopg":
            try:
                cur = self.conn.execute(sql)
                cols = [c.name for c in cur.description] if cur.description else []
                return cols, cur.fetchall()
            except Exception as e:
                raise DBError(str(e).strip())
        cmd = ["psql", "-X", "-q", "-A", "-F", "\t", "-v", "ON_ERROR_STOP=1", "-f", "-"]
        if self.dsn:
            cmd += ["-d", self.dsn]
        p = subprocess.run(cmd, input="SET work_mem = '256MB';\n" + sql + ";\n", capture_output=True, text=True)
        if p.returncode != 0:
            raise DBError(p.stderr.strip())
        lines = p.stdout.rstrip("\n").split("\n")
        cols = lines[0].split("\t")
        rows = [tuple(x.split("\t")) for x in lines[1:] if not x.startswith("(")]
        return cols, rows

    def close(self):
        if self.mode == "psycopg":
            self.conn.close()


def connect(name, dsn=None):
    if name == "sqlite":
        return SQLiteDB()
    if name == "duckdb":
        return DuckDBDB()
    if name in ("postgres", "pg"):
        return PostgresDB(dsn)
    raise DBError("unknown database %s" % name)


def timed(db, sql):
    t = time.perf_counter()
    cols, rows = db.query(sql)
    return cols, rows, time.perf_counter() - t
