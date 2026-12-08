"""Secure Supabase Credential Configuration Helper.

Allows the user to enter their Supabase Session Pooler connection string
privately using a hidden input prompt (getpass) without echoing secrets
to terminal logs, shells, or prompt histories.

Safety guarantees:
- Never prints passwords or full connection URLs.
- Validates before any file write.
- Preserves existing .env configuration (keys, comments, formatting).
- Atomic write via temporary file + os.replace (POSIX) / MoveFileEx (Windows).
- Never modifies .env.local.
- --force required to overwrite existing .env; without --force, refuses if .env exists.
- On validation failure, no file is written (no partial writes).
- Credentials never appear in output, logs, or exception messages.
"""

from __future__ import annotations

import getpass
import os
import stat
import sys
import tempfile
from pathlib import Path
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = BACKEND_DIR / ".env"
ENV_LOCAL_PATH = BACKEND_DIR / ".env.local"
EXPECTED_HOST = "aws-1-ap-southeast-1.pooler.supabase.com"
EXPECTED_PORT = 5432
SUPPORTED_SCHEMES = ("postgresql://", "postgres://", "postgresql+psycopg://")
TARGET_KEY = "RESQNET_DATABASE_URL"


def normalize_and_validate_url(raw_url: str) -> tuple[bool, str, str]:
    """Validate and normalize Supabase connection URI without exposing secrets.

    Returns:
        (is_valid, normalized_url, message)
    """
    if not raw_url or not raw_url.strip():
        return False, "", "Connection string is empty."

    trimmed = raw_url.strip().strip("'\"")

    has_valid_prefix = any(trimmed.startswith(prefix) for prefix in SUPPORTED_SCHEMES)
    if not has_valid_prefix:
        return (
            False,
            "",
            "URL scheme must start with 'postgresql://', 'postgres://', or 'postgresql+psycopg://'.",
        )

    try:
        url_obj = make_url(trimmed)
    except Exception:
        # Never leak raw input or exception details that might contain credentials
        return False, "", "Failed to parse URL: Invalid connection string syntax."

    if not url_obj.username:
        return False, "", "URL is missing username (expected postgres.<project-ref>)."

    if url_obj.password is None or url_obj.password == "":
        return False, "", "URL is missing password."

    if not url_obj.host:
        return False, "", "URL is missing hostname."

    if url_obj.host.lower() != EXPECTED_HOST.lower():
        return (
            False,
            "",
            f"Host is '{url_obj.host}'; expected Supabase Session Pooler host '{EXPECTED_HOST}'.",
        )

    if url_obj.port != EXPECTED_PORT:
        return (
            False,
            "",
            f"Port is {url_obj.port}; expected Session Pooler port {EXPECTED_PORT}.",
        )

    query_params = dict(url_obj.query)
    query_params["sslmode"] = "require"

    normalized_obj = url_obj.set(
        drivername="postgresql+psycopg",
        query=query_params,
    )

    if not normalized_obj.database:
        normalized_obj = normalized_obj.set(database="postgres")

    # render_as_string with hide_password=False keeps the password in the URL
    # (we need it for the .env file); we control output separately
    normalized_url = normalized_obj.render_as_string(hide_password=False)
    return True, normalized_url, "Validation successful."


def parse_env_file(path: Path) -> tuple[dict[str, str], list[str]]:
    """Parse a .env file, returning (key_value_dict, raw_lines).
    
    Preserves comments and blank lines in raw_lines for round-trip writing.
    """
    key_values = {}
    raw_lines = []
    if not path.is_file():
        return key_values, raw_lines

    content = path.read_text(encoding="utf-8")
    for line in content.splitlines(keepends=True):
        raw_lines.append(line)
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" in stripped:
            key, value = stripped.split("=", 1)
            key_values[key.strip()] = value.strip()
    return key_values, raw_lines


def write_env_file_atomic(path: Path, key_values: dict[str, str], raw_lines: list[str] | None = None) -> None:
    """Write .env file atomically, preserving comments and formatting where possible.
    
    Strategy:
    - If raw_lines provided, update the target key in-place, preserving other lines.
      Only the first active occurrence of the target key is replaced with the new value;
      subsequent active occurrences are removed. Comments, blank lines, and unrelated
      keys are preserved in their original order.
    - Otherwise, write all key_values (sorted for determinism).
    - Write to a temporary file in the same directory, then os.replace (POSIX) or
      MoveFileEx with MOVEFILE_REPLACE_EXISTING (Windows).
    - Set restrictive permissions (0o600) on POSIX.
    """
    if raw_lines is None:
        # No existing file structure to preserve; write sorted keys
        output_lines = [f"{k}={v}" for k, v in sorted(key_values.items())]
    else:
        # Update in-place: replace the first occurrence of the target key,
        # remove subsequent active occurrences, preserve everything else.
        target_key = TARGET_KEY
        new_value = key_values.get(target_key, "")
        output_lines = []
        key_replaced = False
        for line in raw_lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key = stripped.split("=", 1)[0].strip()
                if key == target_key:
                    if not key_replaced:
                        # Replace the first active occurrence
                        output_lines.append(f"{target_key}={new_value}\n")
                        key_replaced = True
                    else:
                        # Skip subsequent active occurrences (removes duplicates)
                        continue
                else:
                    output_lines.append(line)
            else:
                output_lines.append(line)
        if not key_replaced:
            # Key didn't exist; append exactly one entry
            output_lines.append(f"{target_key}={new_value}\n")

    # Ensure parent directory exists
    path.parent.mkdir(parents=True, exist_ok=True)

    # Atomic write: temp file in same directory, then replace
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        delete=False,
        prefix=f".{path.name}.tmp.",
        suffix=".tmp",
    ) as tmp:
        tmp.write("".join(output_lines))
        tmp_path = Path(tmp.name)

    try:
        # On Windows, os.replace works atomically for same-volume moves since Python 3.3
        # For extra safety on Windows, we could use MoveFileEx, but os.replace is sufficient
        os.replace(tmp_path, path)
    except Exception:
        # Clean up temp file on failure
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise

    # Restrictive permissions on POSIX (no effect on Windows)
    try:
        path.chmod(0o600)
    except Exception:
        pass


def validate_existing_env() -> bool:
    """Validate backend/.env if it already exists without printing secret."""
    if not ENV_PATH.is_file():
        print(f"Status: {ENV_PATH.name} does not exist.")
        return False

    key_values, _ = parse_env_file(ENV_PATH)
    db_url = key_values.get(TARGET_KEY)

    if not db_url:
        print("Status: RESQNET_DATABASE_URL not found in backend/.env.")
        return False

    is_valid, _, msg = normalize_and_validate_url(db_url)
    if is_valid:
        print("Status: backend/.env is present and RESQNET_DATABASE_URL is structurally valid.")
        try:
            url_obj = make_url(db_url)
            print(f"  Driver:   {url_obj.drivername}")
            print(f"  Host:     {url_obj.host}")
            print(f"  Port:     {url_obj.port}")
            print(f"  Database: {url_obj.database}")
            print(f"  SSL Mode: {url_obj.query.get('sslmode')}")
            print(f"  User/Pass Present: True (Redacted)")
        except Exception:
            pass
        return True
    else:
        print(f"Status: backend/.env validation failed: {msg}")
        return False


def main() -> int:
    # --validate-only: read-only check, never writes
    if "--validate-only" in sys.argv:
        valid = validate_existing_env()
        return 0 if valid else 1

    print("=" * 60)
    print("RESQNET-AI — Supabase Credential Configuration Helper")
    print("=" * 60)
    print("This utility securely writes RESQNET_DATABASE_URL to backend/.env")
    print("Your input will be hidden (no keystrokes echoed on screen).")
    print("No credentials will be logged or displayed.")
    print("-" * 60)

    env_exists = ENV_PATH.is_file()

    if env_exists and "--force" not in sys.argv:
        print(f"ERROR: {ENV_PATH} already exists.")
        print("Use --force to overwrite or --validate-only to check it.")
        return 1

    try:
        raw_input_url = getpass.getpass(
            "Enter Supabase Session Pooler URI (hidden): "
        )
    except (KeyboardInterrupt, EOFError):
        print("\nOperation cancelled.")
        return 1

    is_valid, normalized_url, msg = normalize_and_validate_url(raw_input_url)
    if not is_valid:
        print(f"\n[ERROR] Validation failed: {msg}")
        return 1

    # Parse existing .env to preserve other keys/comments
    existing_kv, existing_raw = parse_env_file(ENV_PATH)

    # Update only the target key
    existing_kv[TARGET_KEY] = normalized_url

    # Atomic write with preservation
    write_env_file_atomic(ENV_PATH, existing_kv, existing_raw)

    print("\n[SUCCESS] backend/.env successfully updated.")
    print("RESQNET_DATABASE_URL is configured with sslmode=require and postgresql+psycopg.")
    print("All credentials have been securely stored and never echoed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())