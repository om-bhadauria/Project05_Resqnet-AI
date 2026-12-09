import sqlite3

dbs = [
    r'F:\RESQNET-DATA\backups\resqnet-local-20261101T135124Z-rev-20261027_0001.db',
    r'F:\RESQNET-DATA\backups\resqnet-local-20261102T213217Z-rev-20261101_0006.db',
    r'F:\RESQNET-DATA\backups\resqnet-local-20261102T222115Z-rev-20261101_0006-pre-0007.db'
]

for db in dbs:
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
        if table == 'users' and count > 0:
            cursor.execute('SELECT id, email, role, is_active FROM users')
            for row in cursor.fetchall():
                print(f'    User: {row}')
        if table == 'organizations' and count > 0:
            cursor.execute('SELECT id, name, is_demo FROM organizations')
            for row in cursor.fetchall():
                print(f'    Org: {row}')
        if table == 'incidents' and count > 0:
            cursor.execute('SELECT id, is_demo, verification_status FROM incidents')
            for row in cursor.fetchall():
                print(f'    Incident: {row}')
    conn.close()
    print()