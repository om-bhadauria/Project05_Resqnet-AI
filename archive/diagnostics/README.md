# RESQNET-AI Diagnostic Scripts Archive

This directory contains diagnostic, verification, and test scripts used during development. These are utility scripts for database inspection, migration debugging, engine testing, and schema verification. They are **not** production deployment scripts.

## Contents

### Root-level scripts (10 files)

| Script | Purpose |
|--------|---------|
| `check_alembic.py` | Checks alembic version and table row counts in specified SQLite databases |
| `check_all_sqlite.py` | Lists tables and row counts for multiple SQLite databases |
| `check_dbs.py` | Comprehensive database inspection across multiple backup and working databases |
| `check_db_privacy.py` | Inspects database schemas and data for privacy-sensitive content (users, orgs, incidents) |
| `check_files.py` | Verifies file existence and computes SHA-256 hashes for specified files |
| `check_report.py` | Scans a markdown report for stale references (HEAD, regression test counts, SQLite claims) |
| `check_schema_parity.py` | Compares SQLite database schema against SQLAlchemy models and Alembic migrations |
| `check_sqlite.py` | Lists tables and row counts in the main SQLite database |
| `verify_report.py` | Verifies a migration report for six specific corrections (HEAD, commit history, test counts, SQLite wording, Alembic head, Supabase claims) |
| `check_schema_parity.py` | Schema comparison utility |

### Backend diagnostic scripts (20 files)

| Script | Purpose |
|--------|---------|
| `backend/check_db.py` | Quick database table and index inspection |
| `backend/debug_inspect.py` | Debug script for inspecting database indexes after manual modification |
| `backend/debug_migration.py` | Debug migration `cdc98fdc5093` with malformed indexes, monkey-patches Alembic ops |
| `backend/debug_migration2.py` | Debug migration with monkey-patched ops, tests from revision 20261126_0009 |
| `backend/debug_migration3.py` | Debug migration starting from revision 20261126_0009 with malformed new index |
| `backend/debug_migration4.py` | Debug migration for recipient_user_id index from revision 20261126_0009 |
| `backend/test_engine.py` | Tests ProcessingEngineImpl instantiation with test settings |
| `backend/test_engine_direct.py` | Direct ProcessingEngineImpl test with minimal setup |
| `backend/test_engine_standalone.py` | Standalone ProcessingEngineImpl test with full service setup |
| `backend/test_migration_failure_injection.py` | Comprehensive test suite for migration `cdc98fdc5093` with 9 scenarios × 3 indexes |
| `backend/test_preserve.py` | Tests .env file parsing and atomic write preservation of comments/quoting |
| `backend/test_sql.py` | Extracts SQL statements from supabase_preflight.py |
| `backend/verify_migration.py` | Lists all migration files with their revision identifiers |
| `backend/test_engine_direct.py` | Direct engine test with minimal dependencies |
| `backend/test_engine_standalone.py` | Standalone engine test with storage and retrieval services |
| `backend/test_migration_failure_injection.py` | Comprehensive migration failure injection test suite |
| `backend/test_preserve.py` | .env file round-trip preservation test |
| `backend/test_sql.py` | SQL statement extractor from preflight script |
| `backend/verify_migration.py` | Migration revision lister |
| `backend/test_engine_direct.py` | Minimal engine test |
| `backend/test_engine_standalone.py` | Full engine test with storage |

## Usage

These scripts are diagnostic utilities for development and testing. They are not intended for production use.

```bash
# Run from repository root
python check_dbs.py
python backend/debug_migration.py
python backend/test_migration_failure_injection.py
```

## Prerequisites

- Python 3.11+
- Repository dependencies installed (`pip install -r backend/requirements.txt`)
- Some scripts require the backend directory on PYTHONPATH
- Some scripts create temporary databases in temp directories

## Safety

These scripts:
- Do not contain credentials, tokens, or private keys
- Do not modify production databases (use temporary/test databases)
- Do not upload or transmit data
- Are read-only or use disposable test databases

## Limitations

- Paths are hardcoded for the original development environment
- May require adjustment for different environments
- Test databases are created in temporary directories and cleaned up automatically
- Some scripts use hardcoded database paths from the original development machine

## Not Included

The following are **not** in this archive:
- Database backup files (`.db`, `.db.manifest.json`) - require private encrypted backup
- Evidence photos - require private encrypted backup
- Debug APKs - available as GitHub Release assets
- Test fixtures and generated databases - reproducible from source
- `login.json` - contains credentials, never archived