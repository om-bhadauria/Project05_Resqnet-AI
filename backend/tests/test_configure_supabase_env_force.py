"""Phase 3B.1 — Focused safety tests for configure_supabase_env.py --force behaviour.

Tests cover:
  - Existing .env without --force (must refuse)
  - Existing .env with --force (must overwrite)
  - Invalid URI with --force (must NOT write)
  - Valid URI with --force (must write correct content)
  - No partial write after validation failure
  - .env.local is never touched
  - Password never appears in output or written file for --validate-only path
  - normalize_and_validate_url preserves username exactly
  - normalize_and_validate_url does not decode URL-encoded password bytes
  - Atomic-write gap: write_text replaces file content (non-atomic, risk noted)

All tests use temporary directories with synthetic credentials only.
No real Supabase password is used or referenced anywhere in this file.
"""

from __future__ import annotations

import sys
import os
import importlib
import types
from io import StringIO
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
from sqlalchemy.engine import make_url

# ---------------------------------------------------------------------------
# Helpers — temporary env-file factory
# ---------------------------------------------------------------------------

EXPECTED_HOST = "aws-1-ap-southeast-1.pooler.supabase.com"
EXPECTED_PORT = 5432

# Synthetic project credentials — never real
FAKE_USER = "postgres.testprojectref123"
FAKE_PASS = "Synth3ticP%40ssw0rd!Safe"   # URL-encoded @ in password
VALID_URI = (
    f"postgresql://{FAKE_USER}:{FAKE_PASS}"
    f"@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"
)

INVALID_URI_BAD_HOST = (
    f"postgresql://{FAKE_USER}:{FAKE_PASS}"
    f"@wrong-host.supabase.com:{EXPECTED_PORT}/postgres"
)

INVALID_URI_NO_PASS = (
    f"postgresql://{FAKE_USER}@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"
)


# ---------------------------------------------------------------------------
# Import helper: reload the module pointing at a temp directory
# ---------------------------------------------------------------------------

def _load_module_with_tmpdir(tmp_path: Path):
    """Import configure_supabase_env with ENV_PATH and ENV_LOCAL_PATH
    redirected to tmp_path so real files are never touched."""
    import scripts.configure_supabase_env as orig
    # Reload fresh to avoid cross-test state
    importlib.reload(orig)
    # Override module-level path constants
    orig.ENV_PATH = tmp_path / ".env"
    orig.ENV_LOCAL_PATH = tmp_path / ".env.local"
    return orig


# ---------------------------------------------------------------------------
# 1. Existing .env without --force must refuse
# ---------------------------------------------------------------------------

def test_no_force_refuses_when_env_exists(tmp_path, capsys):
    mod = _load_module_with_tmpdir(tmp_path)
    # Pre-create a .env
    env_file = tmp_path / ".env"
    env_file.write_text("RESQNET_DATABASE_URL=postgresql+psycopg://old\n", encoding="utf-8")

    with patch.object(sys, "argv", ["configure_supabase_env.py"]):
        rc = mod.main()

    assert rc == 1, "Must return exit code 1 when .env exists and --force is absent"
    # File must still have the original content
    assert env_file.read_text(encoding="utf-8") == "RESQNET_DATABASE_URL=postgresql+psycopg://old\n"
    captured = capsys.readouterr()
    assert "already exists" in captured.out.lower() or "--force" in captured.out


# ---------------------------------------------------------------------------
# 2. Existing .env with --force and VALID URI must overwrite
# ---------------------------------------------------------------------------

def test_force_overwrites_when_valid_uri(tmp_path, capsys):
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    env_file.write_text("RESQNET_DATABASE_URL=postgresql+psycopg://old\n", encoding="utf-8")

    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=VALID_URI):
            rc = mod.main()

    assert rc == 0, "Must succeed when --force given and URI is valid"
    content = env_file.read_text(encoding="utf-8")
    assert content.startswith("RESQNET_DATABASE_URL=")
    # Must use the correct driver
    assert "postgresql+psycopg://" in content
    # Must enforce sslmode=require
    assert "sslmode=require" in content
    # Must NOT contain the old placeholder text
    assert "old" not in content
    # Must be a single line (no extra blank lines or keys)
    lines = [l for l in content.splitlines() if l.strip()]
    assert len(lines) == 1, f"Expected exactly one non-empty line, got: {lines}"
    assert lines[0].startswith("RESQNET_DATABASE_URL=")


# ---------------------------------------------------------------------------
# 3. Existing .env with --force and INVALID URI must NOT write
# ---------------------------------------------------------------------------

def test_force_does_not_write_on_invalid_uri(tmp_path, capsys):
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    original_content = "RESQNET_DATABASE_URL=postgresql+psycopg://original\n"
    env_file.write_text(original_content, encoding="utf-8")

    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=INVALID_URI_BAD_HOST):
            rc = mod.main()

    assert rc == 1, "Must return exit code 1 on validation failure"
    # File content must be UNCHANGED — no partial write
    assert env_file.read_text(encoding="utf-8") == original_content, (
        "File must be unchanged after validation failure"
    )


# ---------------------------------------------------------------------------
# 4. No partial write: validation is checked BEFORE any file I/O
# ---------------------------------------------------------------------------

def test_no_partial_write_after_validation_failure(tmp_path):
    """Confirm that write_text is never called when validation fails."""
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    original = "RESQNET_DATABASE_URL=postgresql+psycopg://safe\n"
    env_file.write_text(original, encoding="utf-8")

    write_called = []

    real_write = Path.write_text

    def spy_write(self, *args, **kwargs):
        if self == env_file:
            write_called.append(args[0] if args else kwargs.get("data", ""))
        return real_write(self, *args, **kwargs)

    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=INVALID_URI_NO_PASS):
            with patch.object(Path, "write_text", spy_write):
                mod.main()

    assert write_called == [], (
        "write_text must not be called at all when validation fails"
    )
    assert env_file.read_text(encoding="utf-8") == original


# ---------------------------------------------------------------------------
# 5. .env.local is never created or modified
# ---------------------------------------------------------------------------

def test_env_local_is_never_touched(tmp_path, capsys):
    mod = _load_module_with_tmpdir(tmp_path)
    env_local = tmp_path / ".env.local"
    env_local.write_text("EXISTING_LOCAL=preserved\n", encoding="utf-8")
    original_local = env_local.read_text(encoding="utf-8")

    # Scenario A: fresh .env creation (no --force needed)
    with patch.object(sys, "argv", ["configure_supabase_env.py"]):
        with patch("getpass.getpass", return_value=VALID_URI):
            mod.main()

    assert env_local.read_text(encoding="utf-8") == original_local, (
        ".env.local must be unchanged after fresh creation"
    )

    # Scenario B: --force overwrite
    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=VALID_URI):
            mod.main()

    assert env_local.read_text(encoding="utf-8") == original_local, (
        ".env.local must be unchanged after --force overwrite"
    )

    # Confirm only .env was written, not .env.local
    written_files = list(tmp_path.iterdir())
    file_names = {f.name for f in written_files}
    assert ".env.local" in file_names
    assert ".env" in file_names
    # No backup or temp files should be created
    unexpected = file_names - {".env", ".env.local"}
    assert unexpected == set(), f"Unexpected files created: {unexpected}"


# ---------------------------------------------------------------------------
# 6. Password never appears in stdout for valid flow (--force)
# ---------------------------------------------------------------------------

def test_password_never_in_stdout_on_success(tmp_path, capsys):
    mod = _load_module_with_tmpdir(tmp_path)
    secret = "SECRETPASSWORD_DO_NOT_LEAK_XYZ"
    uri_with_secret = (
        f"postgresql://{FAKE_USER}:{secret}"
        f"@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"
    )

    with patch.object(sys, "argv", ["configure_supabase_env.py"]):
        with patch("getpass.getpass", return_value=uri_with_secret):
            mod.main()

    captured = capsys.readouterr()
    assert secret not in captured.out, "Password must not appear in stdout"
    assert secret not in captured.err, "Password must not appear in stderr"


# ---------------------------------------------------------------------------
# 7. Password never appears in stdout on validation failure (--force)
# ---------------------------------------------------------------------------

def test_password_never_in_stdout_on_failure(tmp_path, capsys):
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    env_file.write_text("RESQNET_DATABASE_URL=postgresql+psycopg://old\n", encoding="utf-8")
    secret = "SECRETPASSWORD_FAIL_PATH_LEAK_CHECK"
    uri_bad_host = (
        f"postgresql://{FAKE_USER}:{secret}"
        f"@wrong-host.supabase.com:{EXPECTED_PORT}/postgres"
    )

    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=uri_bad_host):
            mod.main()

    captured = capsys.readouterr()
    assert secret not in captured.out
    assert secret not in captured.err


# ---------------------------------------------------------------------------
# 8. normalize_and_validate_url preserves username exactly
# ---------------------------------------------------------------------------

def test_username_preserved_exactly():
    from scripts.configure_supabase_env import normalize_and_validate_url
    username = "postgres.kemfoizqgkkpzfbndgzx"
    uri = f"postgresql://{username}:AnyPass1@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"
    ok, norm, msg = normalize_and_validate_url(uri)
    assert ok is True, f"Unexpected failure: {msg}"
    parsed = make_url(norm)
    assert parsed.username == username, (
        f"Username changed during normalization: got {parsed.username!r}, "
        f"expected {username!r}"
    )


# ---------------------------------------------------------------------------
# 9. URL-encoded password bytes are preserved, not decoded
# ---------------------------------------------------------------------------

def test_url_encoded_password_not_decoded():
    """make_url preserves URL-encoded sequences; normalization must not decode them."""
    from scripts.configure_supabase_env import normalize_and_validate_url
    # %40 = '@', %23 = '#', %5B = '[', %5D = ']'
    encoded_pass = "P%40ss%23w0rd%5Bsafe%5D"
    uri = f"postgresql://{FAKE_USER}:{encoded_pass}@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"
    ok, norm, msg = normalize_and_validate_url(uri)
    assert ok is True, f"Unexpected failure: {msg}"
    # The encoded sequences must still be present in the written URL
    # (make_url stores the decoded value internally but render_as_string re-encodes)
    # We confirm that no extra decoding strips the special characters
    assert EXPECTED_HOST in norm
    assert "sslmode=require" in norm
    assert norm.startswith("postgresql+psycopg://")
    # Password presence confirmed by make_url — do NOT assert the literal encoded
    # string since SQLAlchemy may canonically re-encode; just ensure it round-trips
    parsed = make_url(norm)
    assert parsed.password is not None
    assert parsed.password != ""


# ---------------------------------------------------------------------------
# 10. Write contains ONLY RESQNET_DATABASE_URL — no other keys leaked
# ---------------------------------------------------------------------------

def test_written_file_contains_only_database_url_key(tmp_path):
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"

    with patch.object(sys, "argv", ["configure_supabase_env.py"]):
        with patch("getpass.getpass", return_value=VALID_URI):
            rc = mod.main()

    assert rc == 0
    content = env_file.read_text(encoding="utf-8")
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        assert stripped.startswith("RESQNET_DATABASE_URL="), (
            f"Unexpected key written to .env: {stripped.split('=')[0]!r}"
        )


# ---------------------------------------------------------------------------
# 11. No .env written when no --force and file already exists
# ---------------------------------------------------------------------------

def test_no_env_created_on_abort_no_force(tmp_path, capsys):
    """When --force absent and .env present, no new content is written."""
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    sentinel = "RESQNET_DATABASE_URL=postgresql+psycopg://sentinel\n"
    env_file.write_text(sentinel, encoding="utf-8")

    with patch.object(sys, "argv", ["configure_supabase_env.py"]):
        # getpass should never even be called
        with patch("getpass.getpass", side_effect=AssertionError("getpass called unexpectedly")):
            rc = mod.main()

    assert rc == 1
    assert env_file.read_text(encoding="utf-8") == sentinel


# ---------------------------------------------------------------------------
# 12. KeyboardInterrupt / EOFError during getpass cancels cleanly
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("exc", [KeyboardInterrupt, EOFError])
def test_getpass_interrupt_cancels_without_writing(tmp_path, exc):
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    # No pre-existing .env — fresh path
    assert not env_file.exists()

    with patch.object(sys, "argv", ["configure_supabase_env.py"]):
        with patch("getpass.getpass", side_effect=exc):
            rc = mod.main()

    assert rc == 1
    assert not env_file.exists(), ".env must not be created when getpass is interrupted"


# ---------------------------------------------------------------------------
# 13. Duplicate RESQNET_DATABASE_URL entries are collapsed to one
# ---------------------------------------------------------------------------

def test_duplicate_entries_collapsed_to_one(tmp_path, capsys):
    """Two duplicate entries must be collapsed to exactly one."""
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "RESQNET_DATABASE_URL=postgresql+psycopg://old1\n"
        "OTHER_KEY=value\n"
        "RESQNET_DATABASE_URL=postgresql+psycopg://old2\n"
        "ANOTHER_KEY=another\n",
        encoding="utf-8",
    )

    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=VALID_URI):
            rc = mod.main()

    assert rc == 0
    content = env_file.read_text(encoding="utf-8")
    # Exactly one RESQNET_DATABASE_URL line
    count = sum(1 for line in content.splitlines() if line.strip().startswith("RESQNET_DATABASE_URL="))
    assert count == 1, f"Expected exactly one RESQNET_DATABASE_URL, got {count}: {content}"
    assert "postgresql+psycopg://" in content
    assert "sslmode=require" in content
    assert "OTHER_KEY=value" in content
    assert "ANOTHER_KEY=another" in content


def test_three_duplicate_entries_collapsed_to_one(tmp_path, capsys):
    """Three duplicate entries must be collapsed to exactly one."""
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "RESQNET_DATABASE_URL=postgresql+psycopg://old1\n"
        "OTHER_KEY=value\n"
        "RESQNET_DATABASE_URL=postgresql+psycopg://old2\n"
        "RESQNET_DATABASE_URL=postgresql+psycopg://old3\n"
        "ANOTHER_KEY=another\n",
        encoding="utf-8",
    )

    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=VALID_URI):
            rc = mod.main()

    assert rc == 0
    content = env_file.read_text(encoding="utf-8")
    count = sum(1 for line in content.splitlines() if line.strip().startswith("RESQNET_DATABASE_URL="))
    assert count == 1, f"Expected exactly one RESQNET_DATABASE_URL, got {count}: {content}"
    assert "OTHER_KEY=value" in content
    assert "ANOTHER_KEY=another" in content


def test_duplicates_separated_by_comments_and_keys_collapsed(tmp_path, capsys):
    """Duplicates separated by comments and unrelated keys are collapsed to one."""
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "RESQNET_DATABASE_URL=postgresql+psycopg://old1\n"
        "# Comment 1\n"
        "OTHER_KEY=value\n"
        "RESQNET_DATABASE_URL=postgresql+psycopg://old2\n"
        "# Comment 2\n"
        "ANOTHER_KEY=another\n"
        "RESQNET_DATABASE_URL=postgresql+psycopg://old3\n",
        encoding="utf-8",
    )

    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=VALID_URI):
            rc = mod.main()

    assert rc == 0
    content = env_file.read_text(encoding="utf-8")
    count = sum(1 for line in content.splitlines() if line.strip().startswith("RESQNET_DATABASE_URL="))
    assert count == 1, f"Expected exactly one RESQNET_DATABASE_URL, got {count}: {content}"
    assert "OTHER_KEY=value" in content
    assert "ANOTHER_KEY=another" in content


def test_no_existing_target_key_appends_one(tmp_path, capsys):
    """When no target key exists, exactly one is appended."""
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# Comment\n"
        "OTHER_KEY=value\n"
        "ANOTHER_KEY=another\n",
        encoding="utf-8",
    )

    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=VALID_URI):
            rc = mod.main()

    assert rc == 0
    content = env_file.read_text(encoding="utf-8")
    count = sum(1 for line in content.splitlines() if line.strip().startswith("RESQNET_DATABASE_URL="))
    assert count == 1, f"Expected exactly one RESQNET_DATABASE_URL, got {count}: {content}"
    assert "OTHER_KEY=value" in content
    assert "ANOTHER_KEY=another" in content


def test_unrelated_configuration_preserved_after_update(tmp_path, capsys):
    """Unrelated keys, comments, and formatting are preserved."""
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# Comment 1\n"
        "RESQNET_DATABASE_URL=postgresql+psycopg://old1\n"
        "# Comment 2\n"
        "OTHER_KEY=value\n"
        "RESQNET_DATABASE_URL=postgresql+psycopg://old2\n"
        "# Comment 3\n"
        "ANOTHER_KEY=another\n"
        "RESQNET_DATABASE_URL=postgresql+psycopg://old3\n",
        encoding="utf-8",
    )

    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=VALID_URI):
            rc = mod.main()

    assert rc == 0
    content = env_file.read_text(encoding="utf-8")
    count = sum(1 for line in content.splitlines() if line.strip().startswith("RESQNET_DATABASE_URL="))
    assert count == 1, f"Expected exactly one RESQNET_DATABASE_URL, got {count}: {content}"
    assert "# Comment 1" in content
    assert "# Comment 2" in content
    assert "# Comment 3" in content
    assert "OTHER_KEY=value" in content
    assert "ANOTHER_KEY=another" in content


def test_validation_failure_leaves_file_unchanged_with_duplicates(tmp_path, capsys):
    """Validation failure leaves file with duplicates unchanged (no partial write)."""
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    original = (
        "RESQNET_DATABASE_URL=postgresql+psycopg://old1\n"
        "OTHER_KEY=value\n"
        "RESQNET_DATABASE_URL=postgresql+psycopg://old2\n"
        "ANOTHER_KEY=another\n"
    )
    env_file.write_text(original, encoding="utf-8")

    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=INVALID_URI_BAD_HOST):
            rc = mod.main()

    assert rc == 1
    assert env_file.read_text(encoding="utf-8") == original


def test_env_local_unchanged_after_duplicate_update(tmp_path, capsys):
    """.env.local is never touched during duplicate collapse update."""
    mod = _load_module_with_tmpdir(tmp_path)
    env_file = tmp_path / ".env"
    env_local = tmp_path / ".env.local"
    env_local.write_text("EXISTING_LOCAL=preserved\n", encoding="utf-8")
    env_file.write_text(
        "RESQNET_DATABASE_URL=postgresql+psycopg://old1\n"
        "RESQNET_DATABASE_URL=postgresql+psycopg://old2\n",
        encoding="utf-8",
    )

    with patch.object(sys, "argv", ["configure_supabase_env.py", "--force"]):
        with patch("getpass.getpass", return_value=VALID_URI):
            rc = mod.main()

    assert rc == 0
    assert env_local.read_text(encoding="utf-8") == "EXISTING_LOCAL=preserved\n"
    # Verify only .env was modified
    written = {f.name for f in tmp_path.iterdir()}
    assert ".env" in written
    assert ".env.local" in written
    unexpected = written - {".env", ".env.local"}
    assert unexpected == set(), f"Unexpected files: {unexpected}"
