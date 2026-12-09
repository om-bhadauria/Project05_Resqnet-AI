import os
import tempfile
from sqlalchemy import create_engine, inspect, text
from alembic.config import Config
from alembic import command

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
    
    # Run migration
    os.environ['RESQNET_DATABASE_URL'] = f'sqlite:///{db_path}'
    alembic_cfg = Config('alembic.ini')
    command.upgrade(alembic_cfg, 'cdc98fdc5093')
    
    indexes = inspect(engine).get_indexes('alert_delivery_attempts')
    print('After migration:')
    for idx in indexes:
        print(f'  {idx["name"]}: cols={idx["column_names"]}, unique={idx["unique"]}')
    
    engine.dispose()