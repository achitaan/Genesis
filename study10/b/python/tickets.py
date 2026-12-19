import json
import sqlite3
from contextlib import closing


def handle(method, path, body, db):
    if path != "/tickets" or method not in ("POST", "GET"):
        return 404, "null"
    if method == "POST":
        title = body.strip(" \t\r\n\v\f")
        if not title or len(title.encode("utf-8")) > 100:
            return 422, "null"
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("INSERT INTO tickets (title) VALUES (?)", (title,))
            conn.commit()
        return 201, json.dumps(title)
    with closing(sqlite3.connect(db)) as conn:
        rows = conn.execute("SELECT id, title FROM tickets ORDER BY id ASC")
        return 200, json.dumps([{"id": key, "title": title} for key, title in rows])
