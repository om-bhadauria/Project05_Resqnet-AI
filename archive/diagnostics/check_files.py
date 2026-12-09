import os
import hashlib

files = [
    "backend/scripts/configure_supabase_env.py",
    "backend/scripts/supabase_preflight.py",
    "backend/tests/test_configure_supabase_env.py",
    "backend/tests/test_configure_supabase_env_force.py",
    "backend/tests/test_supabase_preflight.py",
    "docs/supabase_schema_migration_phase3_report.md",
]

for f in files:
    if os.path.exists(f):
        with open(f, 'r', encoding='utf-8') as fp:
            lines = fp.readlines()
        with open(f, 'rb') as fp:
            content = fp.read()
        sha256 = hashlib.sha256(content).hexdigest()
        print(f"File: {f}")
        print(f"  Lines: {len(content.splitlines())}")
        print(f"  SHA256: {hashlib.sha256(content).hexdigest()}")
        print(f"  Exists: {os.path.exists(f)}")
        print()
    else:
        print(f"File: {f} - NOT FOUND")
        print()