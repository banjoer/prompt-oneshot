#!/usr/bin/env python3
"""Build the reference and variant fixtures. Standard library only."""
import pathlib
import sqlite3

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()

for db_name, seed_name in (
    ("jobs.db", "seed_reference.sql"),
    ("variant.db", "seed_variant.sql"),
):
    path = HERE / db_name
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executescript((HERE / seed_name).read_text())
    con.commit()
    con.close()
    print(f"wrote {path}")
