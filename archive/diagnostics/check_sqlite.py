import sqlite3

conn = sqlite3.connect('backend/resqnet-local.db')
cursor = conn.execute('SELECT name FROM sqlite_master WHERE type="table" AND name NOT LIKE "sqlite_%" ORDER BY name')
tables = [row[0] for row in cursor.fetchall()]
print('Tables in resqnet-local.db:', tables)
for t in tables:
    try:
        count = conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
        print(f'  {t}: {count} rows')
    except Exception as e:
        print(f'  {t}: ERROR - {e}')
conn.close()