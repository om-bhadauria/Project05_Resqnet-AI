"""Focused tests for Supabase Credential Configuration Helper.

Tests URL validation, scheme normalization, SSL enforcement, URL-encoded
passwords, bracketed passwords, port checks, and secret redaction.
"""

from __future__ import annotations

import os
from pathlib import Path
import pytest
from scripts.configure_supabase_env import (
    EXPECTED_HOST,
    EXPECTED_PORT,
    normalize_and_validate_url,
)

SAMPLE_PROJECT = "testproject123"
SAMPLE_USER = f"postgres.{SAMPLE_PROJECT}"
BASE_URI = f"postgresql://{SAMPLE_USER}:secretpass123@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"


def test_actual_supabase_hostname():
    """Verify that the exact Supabase session pooler hostname is supported."""
    ok, norm, msg = normalize_and_validate_url(BASE_URI)
    assert ok is True
    assert EXPECTED_HOST in norm
    assert f":{EXPECTED_PORT}/" in norm
    assert "sslmode=require" in norm
    assert norm.startswith("postgresql+psycopg://")


def test_both_supported_schemes():
    """Verify postgresql://, postgres://, and postgresql+psycopg:// are supported."""
    for scheme in ("postgresql", "postgres", "postgresql+psycopg"):
        uri = f"{scheme}://{SAMPLE_USER}:secretpass123@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"
        ok, norm, msg = normalize_and_validate_url(uri)
        assert ok is True, f"Failed for scheme {scheme}: {msg}"
        assert norm.startswith("postgresql+psycopg://")

    # Unsupported scheme
    ok, norm, msg = normalize_and_validate_url(
        f"mysql://{SAMPLE_USER}:secretpass123@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"
    )
    assert ok is False
    assert "scheme must start with" in msg.lower()


def test_port_validation():
    """Verify that only the Session Pooler port 5432 is accepted."""
    # Correct port
    ok, _, _ = normalize_and_validate_url(
        f"postgresql://{SAMPLE_USER}:secretpass123@{EXPECTED_HOST}:5432/postgres"
    )
    assert ok is True

    # Transaction pooler port 6543 should be rejected
    ok, _, msg = normalize_and_validate_url(
        f"postgresql://{SAMPLE_USER}:secretpass123@{EXPECTED_HOST}:6543/postgres"
    )
    assert ok is False
    assert "expected session pooler port 5432" in msg.lower()

    # Local port 5433 should be rejected
    ok, _, msg = normalize_and_validate_url(
        f"postgresql://{SAMPLE_USER}:secretpass123@{EXPECTED_HOST}:5433/postgres"
    )
    assert ok is False
    assert "5432" in msg


def test_ssl_mode_enforcement():
    """Verify that sslmode=require is enforced regardless of input."""
    # Without sslmode query param
    ok, norm1, _ = normalize_and_validate_url(BASE_URI)
    assert ok is True
    assert "sslmode=require" in norm1

    # With existing sslmode=require
    ok, norm2, _ = normalize_and_validate_url(f"{BASE_URI}?sslmode=require")
    assert ok is True
    assert "sslmode=require" in norm2

    # With sslmode=disable (must be overridden to require)
    ok, norm3, _ = normalize_and_validate_url(f"{BASE_URI}?sslmode=disable")
    assert ok is True
    assert "sslmode=require" in norm3
    assert "sslmode=disable" not in norm3


def test_url_encoded_and_special_character_passwords():
    """Verify URL-encoded passwords and passwords with special characters."""
    # Password with URL-encoded characters (%40 is @, %23 is #, %21 is !)
    encoded_pass = "P%40ss%23word%21"
    uri_encoded = f"postgresql://{SAMPLE_USER}:{encoded_pass}@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"
    ok, norm, msg = normalize_and_validate_url(uri_encoded)
    assert ok is True, f"Failed for encoded password: {msg}"
    assert encoded_pass in norm

    # Password containing brackets (e.g. pass[123] or [YOUR_PASSWORD])
    # This was the exact bug that broke urllib.parse with IPv4/IPv6 error
    for bracket_pass in ("pass[123]", "[YOUR_PASSWORD]", "test_pwd_with_[brackets]"):
        uri_bracket = f"postgresql://{SAMPLE_USER}:{bracket_pass}@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"
        ok, norm, msg = normalize_and_validate_url(uri_bracket)
        assert ok is True, f"Failed for bracketed password '{bracket_pass}': {msg}"
        assert norm.startswith("postgresql+psycopg://")
        assert EXPECTED_HOST in norm


def test_malformed_urls_and_missing_components():
    """Verify clean validation failures on malformed or incomplete URIs."""
    # Empty string
    ok, _, msg = normalize_and_validate_url("")
    assert ok is False
    assert "empty" in msg.lower()

    # Missing username
    ok, _, msg = normalize_and_validate_url(
        f"postgresql://:secretpass@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"
    )
    assert ok is False
    assert "missing username" in msg.lower()

    # Missing password
    ok, _, msg = normalize_and_validate_url(
        f"postgresql://{SAMPLE_USER}@{EXPECTED_HOST}:{EXPECTED_PORT}/postgres"
    )
    assert ok is False
    assert "missing password" in msg.lower()

    # Wrong hostname
    ok, _, msg = normalize_and_validate_url(
        f"postgresql://{SAMPLE_USER}:secretpass@aws-0-us-east-1.pooler.supabase.com:5432/postgres"
    )
    assert ok is False
    assert "expected supabase session pooler host" in msg.lower()

    # Completely malformed string
    ok, _, msg = normalize_and_validate_url("totally-not-a-url")
    assert ok is False


def test_secret_redaction_in_messages():
    """Verify that password is never included in validation error messages."""
    secret = "SuperSecretPasswordDoNotLeak999"
    bad_uri = f"postgresql://{SAMPLE_USER}:{secret}@wrong-host.supabase.com:5432/postgres"
    ok, norm, msg = normalize_and_validate_url(bad_uri)
    assert ok is False
    assert secret not in msg
    assert secret not in norm

    malformed_with_secret = f"postgresql://bad:uri:with:{secret}"
    ok, norm, msg = normalize_and_validate_url(malformed_with_secret)
    assert ok is False
    assert secret not in msg
