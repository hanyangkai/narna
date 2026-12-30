"""A deploy meets a database made by older code. create_all adds new tables but never a new column, so a column
missing from database._migrate_schema works in every other test and fails in production on the first query."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import MetaData, Table, create_engine, inspect

from app import database
from app.database import Base

# The production columns of 2026-12-30. Leave this file as it is: it stands for a database that has to be upgraded.
OLD = json.loads((Path(__file__).parent / "data" / "schema_2026-12-30.json").read_text())


def test_every_new_column_reaches_an_existing_database(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/old.db")
    old = MetaData()
    for table in Base.metadata.sorted_tables:
        if table.name in OLD:
            Table(table.name, old, *(c._copy() for c in table.columns if c.name in OLD[table.name] and not c.foreign_keys),
                  *(type(c)(c.name, c.type) for c in table.columns if c.name in OLD[table.name] and c.foreign_keys))
    old.create_all(engine)

    monkeypatch.setattr(database, "engine", engine)
    Base.metadata.create_all(engine)
    database._migrate_schema()

    now = inspect(engine)
    missing = {t.name: gone for t in Base.metadata.sorted_tables
               if (gone := {c.name for c in t.columns} - {c["name"] for c in now.get_columns(t.name)})}
    assert missing == {}, "add these columns to _migrate_schema in app/database.py"
