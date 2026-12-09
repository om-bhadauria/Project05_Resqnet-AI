"""Compare SQLite database schema against SQLAlchemy models and Alembic migrations."""
import sys
sys.path.insert(0, 'backend')

from sqlalchemy import create_engine, inspect
from app.core.models import Base
from app.core.config import LOCAL_SQLITE_URL

# Create engine and inspector
engine = create_engine(LOCAL_SQLITE_URL)
inspector = inspect(engine)

# Get expected tables from SQLAlchemy models
expected_tables = set(Base.metadata.tables.keys())
print("=== EXPECTED TABLES (from SQLAlchemy models) ===")
for t in sorted(expected_tables):
    print(f"  {t}")

# Get actual tables from database
actual_tables = set(inspector.get_table_names())
print("\n=== ACTUAL TABLES (from SQLite database) ===")
for t in sorted(actual_tables):
    print(f"  {t}")

# Compare
print("\n=== MISSING TABLES (in models but not in DB) ===")
missing = expected_tables - actual_tables
for t in sorted(missing):
    print(f"  {t}")

print("\n=== EXTRA TABLES (in DB but not in models) ===")
extra = actual_tables - expected_tables
for t in sorted(extra):
    print(f"  {t}")

print("\n=== COMMON TABLES ===")
common = expected_tables & actual_tables
for t in sorted(common):
    print(f"  {t}")

# For common tables, compare columns
print("\n=== COLUMN COMPARISON (common tables) ===")
for table_name in sorted(common):
    model_table = Base.metadata.tables[table_name]
    model_columns = {c.name: c for c in model_table.columns}
    actual_columns = {c['name']: c for c in inspector.get_columns(table_name)}
    
    print(f"\n  Table: {table_name}")
    
    # Missing columns
    missing_cols = set(model_columns.keys()) - set(actual_columns.keys())
    if missing_cols:
        print(f"    MISSING COLUMNS: {sorted(missing_cols)}")
    
    # Extra columns
    extra_cols = set(actual_columns.keys()) - set(model_columns.keys())
    if extra_cols:
        print(f"    EXTRA COLUMNS: {sorted(extra_cols)}")
    
    # Type mismatches
    for col_name in sorted(set(model_columns.keys()) & set(actual_columns.keys())):
        model_col = model_columns[col_name]
        actual_col = actual_columns[col_name]
        
        model_type = str(model_col.type)
        actual_type = str(actual_col['type'])
        
        # Normalize types for comparison
        if model_type != actual_type:
            print(f"    TYPE MISMATCH {col_name}: model={model_type} actual={actual_type}")

# Check indexes
print("\n=== INDEX COMPARISON ===")
for table_name in sorted(common):
    model_table = Base.metadata.tables[table_name]
    model_indexes = {idx.name: idx for idx in model_table.indexes}
    actual_indexes = {idx['name']: idx for idx in inspector.get_indexes(table_name)}
    
    missing_idx = set(model_indexes.keys()) - set(actual_indexes.keys())
    if missing_idx:
        print(f"  {table_name} MISSING INDEXES: {sorted(missing_idx)}")

# Check foreign keys
print("\n=== FOREIGN KEY COMPARISON ===")
for table_name in sorted(common):
    model_table = Base.metadata.tables[table_name]
    model_fks = set()
    for fk in model_table.foreign_keys:
        model_fks.add((fk.column.name, fk.target_fullname))
    
    actual_fks = set()
    for fk in inspector.get_foreign_keys(table_name):
        for col in fk['constrained_columns']:
            actual_fks.add((col, f"{fk['referred_table']}.{fk['referred_columns'][0]}"))
    
    missing_fks = model_fks - actual_fks
    if missing_fks:
        print(f"  {table_name} MISSING FKS: {missing_fks}")
    
    extra_fks = actual_fks - model_fks
    if extra_fks:
        print(f"  {table_name} EXTRA FKS: {extra_fks}")

# Check unique constraints
print("\n=== UNIQUE CONSTRAINT COMPARISON ===")
for table_name in sorted(common):
    model_table = Base.metadata.tables[table_name]
    model_uniques = set()
    for uc in model_table.constraints:
        if hasattr(uc, 'columns') and len(uc.columns) > 0:
            cols = tuple(sorted(c.name for c in uc.columns))
            if len(cols) > 0:
                model_uniques.add(cols)
    
    actual_uniques = set()
    for uc in inspector.get_unique_constraints(table_name):
        cols = tuple(sorted(uc['column_names']))
        if len(cols) > 0:
            actual_uniques.add(cols)
    
    missing_uc = model_uniques - actual_uniques
    if missing_uc:
        print(f"  {table_name} MISSING UNIQUE: {missing_uc}")
    
    extra_uc = actual_uniques - model_uniques
    if extra_uc:
        print(f"  {table_name} EXTRA UNIQUE: {extra_uc}")

engine.dispose()

print("\n=== SUMMARY ===")
if not missing and not extra:
    print("TABLES: MATCH")
else:
    print(f"TABLES: MISMATCH - {len(missing)} missing, {len(extra)} extra")

sys.exit(1 if (missing or extra) else 0)