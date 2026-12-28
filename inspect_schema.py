from data_bridge import _connect

c = _connect()

tables = c.execute("""
    SELECT name
    FROM sqlite_master
    WHERE type = 'table'
""").fetchall()

for table in tables:
    table_name = table[0]

    print("\n" + "=" * 50)
    print(f"TABLE: {table_name}")
    print("=" * 50)

    columns = c.execute(
        f'PRAGMA table_info("{table_name}")'
    ).fetchall()

    for column in columns:
        print(
            f"Column: {column[1]} | "
            f"Type: {column[2]} | "
            f"Primary Key: {column[5]}"
        )

c.close()