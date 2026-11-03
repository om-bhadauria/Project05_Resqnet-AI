"""CDSE readiness command.

Usage, from the ``backend`` directory::

    python -m app.satellite.preflight
    python -m app.satellite.preflight --json
    python -m app.satellite.preflight --verify-auth --json

Without ``--verify-auth`` the command is strictly offline. With it, exactly one
OAuth2 client-credentials token request is made, and only when
``RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED=true``. It never calls the catalog,
OData, S3, or a download endpoint. The report never contains a client ID,
client secret, access token, authorization header, or absolute storage path.

Exit codes: 0 READY_FOR_AUTHORIZED_DISCOVERY, 1 BLOCKED, 2 CONFIGURED_NOT_VERIFIED,
3 NOT_CONFIGURED, 4 configuration could not be loaded,
5 AUTHENTICATED_NOT_AUTHORIZED.
"""

from __future__ import annotations

import argparse
import json
import sys

from app.core.config import Settings
from app.satellite.authentication import verify_cdse_authentication
from app.satellite.preflight import (
    CdseReadinessReport,
    ReadinessStatus,
    build_cdse_readiness,
    redact_text,
)


EXIT_CODES = {
    ReadinessStatus.READY_FOR_AUTHORIZED_DISCOVERY: 0,
    ReadinessStatus.BLOCKED: 1,
    ReadinessStatus.CONFIGURED_NOT_VERIFIED: 2,
    ReadinessStatus.NOT_CONFIGURED: 3,
    ReadinessStatus.AUTHENTICATED_NOT_AUTHORIZED: 5,
}
EXIT_CONFIGURATION_ERROR = 4


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.satellite.preflight",
        description=(
            "Report offline CDSE configuration and storage readiness. "
            "Makes no external request."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the complete redacted readiness report as JSON.",
    )
    parser.add_argument(
        "--verify-auth",
        action="store_true",
        help=(
            "Make exactly one CDSE OAuth token request when live authentication "
            "testing is explicitly authorized. No catalog request is made."
        ),
    )
    return parser


def _human_report(report: CdseReadinessReport) -> str:
    storage = report.storage
    lines = [
        "RESQNET AI - CDSE offline readiness preflight",
        f"Status: {report.status.value}",
        f"Provider: {report.provider} ({report.configuration_status})",
        "Authentication configured: "
        + ("yes" if report.authentication.configured else "no"),
        "Live authentication test authorized: "
        + ("yes" if report.authentication.live_test_authorized else "no"),
        "Authentication verification: "
        + (
            "verified in this run"
            if report.authentication.verified
            else report.authentication.outcome
        ),
        f"Authentication detail: {report.authentication.detail}",
        f"Catalog adapter available: {'yes' if report.catalog_adapter.available else 'no'}",
        "Live discovery authorized: "
        + ("yes" if report.live_discovery_authorized else "no"),
        f"Storage root: {storage.root_label or '(not configured)'}",
        f"Storage root accessible: {'yes' if storage.root_exists and storage.root_writable else 'no'}",
        f"Storage layout complete: {'yes' if storage.layout_complete else 'no'}",
        f"Volume free: {storage.volume_free_bytes if storage.volume_free_bytes is not None else 'unknown'} bytes",
        f"Quota: {storage.quota_bytes} bytes; reserve: {storage.reserve_bytes} bytes",
        f"Storage ready for one maximum-size product above reserve: {'yes' if storage.ready else 'no'}",
        f"Network calls made: {'yes' if report.network_calls_made else 'no'}",
    ]
    if report.blockers:
        lines.append("Blockers:")
        lines.extend(f"  - {item}" for item in report.blockers)
    lines.append("Limitations:")
    lines.extend(f"  - {item}" for item in report.limitations)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        settings = Settings.from_environment(
            require_complete_satellite_credentials=False
        )
    except Exception as exc:  # Configuration load errors never contain a CDSE secret.
        message = redact_text(f"Configuration could not be loaded: {exc}")
        print(message, file=sys.stderr)
        return EXIT_CONFIGURATION_ERROR

    verification = (
        verify_cdse_authentication(settings) if args.verify_auth else None
    )
    report = build_cdse_readiness(settings, verification=verification)
    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        print(_human_report(report))
    return EXIT_CODES[report.status]


if __name__ == "__main__":
    raise SystemExit(main())
