import os
import tempfile
from sqlalchemy import create_engine, inspect, text
from alembic.config import Config
from alembic import command
from alembic import op
import sqlalchemy as sa

# Monkey-patch op.drop_index and op.create_index to see what's called
original_drop_index = op.drop_index
original_create_index = op.create_index

def debug_drop_index(*args, **kwargs):
    print(f'DEBUG: op.drop_index called with args={args}, kwargs={kwargs}')
    return original_drop_index(*args, **kwargs)

def debug_create_index(*args, **kwargs):
    print(f'DEBUG: op.create_index called with args={args}, kwargs={kwargs}')
    return original_create_index(*args, **kwargs)

op.drop_index = debug_drop_index
op.create_index = debug_create_index

with tempfile.TemporaryDirectory() as tmpdir:
    db_path = os.path.join(tmpdir, 'test_debug.db')
    
    # Create at head
    os.environ['RESQNET_DATABASE_URL'] = f'sqlite:///{db_path}'
    alembic_cfg = Config('alembic.ini')
    command.upgrade(alembic_cfg, 'cdc98fdc5093')
    
    engine = create_engine(f'sqlite:///{db_path}')
    
    # Make new index malformed (composite)
    with engine.begin() as conn:
        conn.execute(text('DROP INDEX "ix_alert_delivery_attempts_alert_id"'))
        conn.execute(text('CREATE INDEX "ix_alert_delivery_attempts_alert_id" ON "alert_delivery_attempts" ("alert_id", "status")'))
    
    indexes = inspect(engine).get_indexes('alert_delivery_attempts')
    print('Before migration:')
    for idx in indexes:
        print(f'  {idx["name"]}: cols={idx["column_names"]}, unique={idx["unique"]}')
    
    print('\n--- Running migration ---')
    # Run migration
    os.environ['RESQNET_DATABASE_URL'] = f'sqlite:///{db_path}'
    alembic_cfg = Config('alembic.ini')
    command.upgrade(alembic_cfg, 'cdc98fdc5093')
    
    print('\n--- After migration ---')
    indexes = inspect(engine).get_indexes('alert_delivery_attempts')
    for idx in indexes:
        print(f'  {idx["name"]}: cols={idx["column_names"]}, unique={idx["unique"]}')
    
    engine.dispose()