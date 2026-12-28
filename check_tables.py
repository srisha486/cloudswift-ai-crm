from data_bridge import _connect

c = _connect()

tables = c.execute(
    "SELECT name FROM sqlite_master WHERE type = ?",
    ("table",)
).fetchall()

print("Database tables:")
print([row[0] for row in tables])

c.close()