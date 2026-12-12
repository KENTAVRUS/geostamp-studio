import json
import sqlite3
from contextlib import closing


class Store:
    def __init__(self, path):
        self.path = path
        self.query(
            "CREATE TABLE IF NOT EXISTS items(kind TEXT,name TEXT,data TEXT,PRIMARY KEY(kind,name))"
        )

    def query(self, sql, *args):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql, args).fetchall()

    def save(self, kind, name, data):
        self.query(
            "INSERT OR REPLACE INTO items VALUES(?,?,?)",
            kind,
            name,
            json.dumps(data, ensure_ascii=False),
        )

    def names(self, kind):
        return [
            r[0]
            for r in self.query(
                "SELECT name FROM items WHERE kind=? ORDER BY rowid DESC", kind
            )
        ]

    def load(self, kind, name):
        r = self.query("SELECT data FROM items WHERE kind=? AND name=?", kind, name)
        return json.loads(r[0][0]) if r else None

    def delete(self, kind, name):
        self.query("DELETE FROM items WHERE kind=? AND name=?", kind, name)
