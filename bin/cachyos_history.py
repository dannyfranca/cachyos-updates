import sqlite3
from contextlib import closing
from pathlib import Path

WEEK = 7 * 86400


def observe(source, version, identity, now, published=0):
    directory = Path.home() / ".local/state/cachyos-updates"
    directory.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(directory / "releases.db")) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS releases (
            source TEXT, version TEXT, identity TEXT, seen REAL,
            PRIMARY KEY (source, version))""")
        db.execute("""INSERT INTO releases VALUES (?, ?, ?, ?)
            ON CONFLICT(source, version) DO UPDATE SET
                identity = excluded.identity,
                seen = CASE WHEN releases.identity != excluded.identity THEN excluded.seen
                            ELSE max(releases.seen, ?) END""",
                   (source, version, identity, max(now, published), published))
        rows = db.execute("SELECT version, identity, seen FROM releases WHERE source = ?", (source,))
        return [(v, key, seen + WEEK) for v, key, seen in rows]
