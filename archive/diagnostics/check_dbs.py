import sqlite3

dbs = [
    r'F:\RESQNET-DATA\backups\resqnet-local-20261101T135124Z-rev-20261027_0001.db',
    r'F:\RESQNET-DATA\backups\resqnet-local-20261102T213217Z-rev-20261101_0006.db',
    r'F:\RESQNET-DATA\backups\resqnet-local-20261102T222115Z-rev-20261101_0006-pre-0007.db',
    r'E:\project\RESQNET-AI\backups\resqnet-local.migration-test-20261129.db',
    r'E:\project\RESQNET-AI\backups\resqnet-local.pre-migration.20261128-191105.db',
    r'E:\project\RESQNET-AI\resqnet-local.db',
    r'E:\project\RESQNET-AI\resqnet-local.before-citizen-reset.20261128-161413.db',
    r'E:\project\RESQNET-AI\test.db'
]

for db in dbs:
    try:
        conn = sqlite3.connect(db)
        cursor = conn.cursor()
        cursor.execute('SELECT name FROM sqlite_master WHERE type="table"')
        tables = [row[0] for row in cursor.fetchall()]
        print(f'=== {db} ===')
        print(f'Tables: {tables}')
        for table in tables:
            cursor.execute(f'SELECT COUNT(*) FROM {table}')
            count = cursor.fetchone()[0]
            cursor.execute(f'PRAGMA table_info({table})')
            cols = [row[1] for row in cursor.fetchall()]
            print(f'  {table}: {count} rows, cols={cols}')
        conn.close()
    except Exception as e:
        print(f'=== {db} === ERROR: {e}')