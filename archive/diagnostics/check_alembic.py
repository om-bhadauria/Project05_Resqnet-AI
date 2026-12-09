import sqlite3
import os

db_files = [
    'backend/.migration-check.db',
    'backend/.migration-check-2.db',
    'backend/.migration-check-3.db',
]

for db_file in db_files:
    if os.path.exists(db_file):
        print(f"\n=== {db_file} ===")
        try:
            conn = sqlite3.connect(db_file)
            # Check alembic version
            rev = conn.execute('SELECT version_num FROM alembic_version LIMIT 1').fetchone()
            print(f'Alembic revision: {rev[0] if rev else "None"}')
            
            # Check all tables
            cursor = conn.execute('SELECT name FROM sqlite_master WHERE type="table" AND name NOT LIKE "sqlite_%" ORDER BY name')
            tables = [row[0] for row in cursor.fetchall()]
            print(f'Tables: {tables}')
            for t in tables:
                try:
                    count = conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                    print(f'  {t}: {count} rows')
                except Exception as e:
                    print(f'  {t}: ERROR - {e}')
            conn.close()
        except Exception as e:
            print(f'ERROR opening {db_file}: {e}')
    else:
        print(f"\n=== {db_file} ===")
        print("File does not exist")