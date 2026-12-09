import os
import tempfile
from sqlalchemy import create_engine, inspect, text
from alembic.config import Config
from alembic import command

with tempfile.TemporaryDirectory() as tmpdir:
    db_path = os.path.join(tmpdir, 'test_debug.db')
    
    # Create at 20261126_0009
    os.environ['RESQNET_DATABASE_URL'] = f'sqlite:///{db_path}'
    alembic_cfg = Config('alembic.ini')
    command.upgrade(alembic_cfg, '20261126_0009')
    
    engine = create_engine(f'sqlite:///{db_path}')
    
    # Drop old, create malformed new
    with engine.begin() as conn:
        conn.execute(text('DROP INDEX "ix_alert_delivery_recipient_user_id"'))
        conn.execute(text('CREATE INDEX "ix_alert_delivery_attempts_recipient_user_id" ON "alert_delivery_attempts" ("recipient_user_id", "status")'))
    
    indexes = inspect(engine).get_indexes('alert_delivery_attempts')
    print('Indexes after manual modification:')
    for idx in indexes:
        print(f'  {idx["name"]}: cols={idx["column_names"]}, unique={idx["unique"]}')
    
    engine.dispose()