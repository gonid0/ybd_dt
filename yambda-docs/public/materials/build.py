"""Load the three local Yambda-50M Parquet files into a verified DuckDB."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

database = Path(__file__).resolve().parent
os.chdir(database.parent)
output = database / "yambda.duckdb"
if output.exists():
    raise SystemExit(f"Database already exists: {output}")

with TemporaryDirectory(prefix="yambda-build-", dir=database) as temp:
    staging = Path(temp) / output.name
    with duckdb.connect(str(staging), config={"threads": 2, "memory_limit": "1500MB"}) as db:
        db.execute((database / "load.sql").read_text())
        stats = db.execute("""
            SELECT (SELECT count(*) FROM events),
                   (SELECT count(*) FROM users),
                   (SELECT count(*) FROM tracks),
                   (SELECT count(*) FROM listens),
                   (SELECT count(*) FROM track_artists),
                   (SELECT count(*) FROM track_albums)
        """).fetchone()
        assert stats[:4] == (47_790_449, 10_000, 934_057, 46_467_212), stats
        db.execute("CHECKPOINT")
    with duckdb.connect(str(staging), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM events").fetchone()[0] == stats[0]
    os.link(staging, output)
print(dict(zip(("events", "users", "tracks", "listens", "track_artists", "track_albums"), stats)))
print(output)
