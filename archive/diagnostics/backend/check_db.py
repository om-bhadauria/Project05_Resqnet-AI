from sqlalchemy import create_engine, inspect

engine = create_engine('sqlite:///./resqnet-local.db')
insp = inspect(engine)
print('Tables:', insp.get_table_names())
for table in ['alert_delivery_attempts', 'citizen_notification_preferences', 'alerts']:
    if table in insp.get_table_names():
        indexes = insp.get_indexes(table)
        print(f'\n{table} indexes:')
        for idx in indexes:
            print(f'  {idx["name"]}: cols={idx["column_names"]}, unique={idx["unique"]}')