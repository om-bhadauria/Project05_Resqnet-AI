from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import secrets
from urllib.parse import urlparse


DEFAULT_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
)
LOCAL_SQLITE_URL = "sqlite:///./resqnet-local.db"
GIB = 1024**3


def load_backend_env() -> None:
    """Load simple local backend .env values without overriding real environment."""
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int) -> int:
    raw = os.getenv(name)
    value = default if raw is None or not raw.strip() else int(raw)
    if value < minimum:
        raise RuntimeError(f"{name} must be at least {minimum}.")
    return value


def _storage_root_from_environment() -> str:
    """Resolve the storage root, accepting the newer ``RESQNET_DATA_ROOT`` alias.

    Both names are supported so existing deployments keep working. Setting both
    to different locations is ambiguous and therefore rejected; identical values
    (compared case-insensitively, as Windows paths are) are accepted.
    """

    legacy = os.getenv("RESQNET_STORAGE_ROOT")
    alias = os.getenv("RESQNET_DATA_ROOT")
    if legacy is not None and alias is not None:
        if os.path.normcase(os.path.normpath(legacy.strip())) != os.path.normcase(
            os.path.normpath(alias.strip())
        ):
            raise RuntimeError(
                "RESQNET_STORAGE_ROOT and RESQNET_DATA_ROOT are both set but "
                "name different directories. Remove one or make them match."
            )
        root = legacy
    elif legacy is not None:
        root = legacy
    elif alias is not None:
        root = alias
    else:
        root = r"F:\RESQNET-DATA"
    root = root.strip()
    if not root:
        raise RuntimeError(
            "RESQNET_STORAGE_ROOT (or RESQNET_DATA_ROOT) must not be blank."
        )
    return root


def _normalize_database_url(url: str) -> str:
    """Point provider-issued PostgreSQL URLs at the installed psycopg driver.

    Render (and Heroku-style providers) hand out ``postgresql://`` URLs, which
    SQLAlchemy resolves to psycopg2. This project ships psycopg 3 instead, so
    the driver must be explicit. Non-PostgreSQL URLs pass through untouched.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def _parse_cors_origins(raw: str, environment: str) -> tuple[str, ...]:
    origins: list[str] = []
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if not origin:
            continue
        if "*" in origin:
            raise RuntimeError(
                "Wildcard CORS origins are not allowed; configure explicit origins."
            )
        parsed = urlparse(origin)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise RuntimeError(f"Invalid CORS origin configured: {origin!r}.")
        if origin not in origins:
            origins.append(origin)

    if not origins:
        if environment == "production":
            raise RuntimeError("RESQNET_CORS_ORIGINS must list explicit origins in production.")
        return DEFAULT_CORS_ORIGINS
    return tuple(origins)


@dataclass(frozen=True)
class Settings:
    app_name: str
    environment: str
    database_url: str
    token_secret: str
    token_ttl_minutes: int
    cors_origins: tuple[str, ...]
    seed_demo_data: bool
    demo_password: str
    # Development/test convenience only. The demo-session route additionally
    # requires a loopback client and seeded demo data; production never enables
    # it because demo seeding is rejected there.
    demo_auto_login: bool = False
    weather_provider: str = "open_meteo"
    weather_base_url: str = "https://api.open-meteo.com/v1/forecast"
    weather_timeout_seconds: float = 5.0
    weather_stale_after_minutes: int = 60
    weather_cache_ttl_seconds: int = 60
    weather_cache_max_entries: int = 128
    weather_api_key: str = field(default="", repr=False)
    rate_limit_enabled: bool = True
    rate_limit_window_seconds: int = 60
    rate_limit_default_requests: int = 240
    rate_limit_auth_requests: int = 10
    rate_limit_incident_create_requests: int = 20
    rate_limit_weather_requests: int = 30
    rate_limit_refresh_requests: int = 3
    rate_limit_refresh_read_requests: int = 60
    rate_limit_max_clients: int = 4096
    max_request_bytes: int = 1_048_576
    refresh_body_max_bytes: int = 4_096
    # Incident photo evidence is uploaded as a raw binary body. It has its own
    # cap because the JSON API limit is far too small for a phone photo. The
    # value bounds both the request body and the stored image.
    incident_evidence_max_bytes: int = 5 * 1024 * 1024
    rate_limit_incident_evidence_requests: int = 12
    # Manual live refresh (Phase 1). These bound one public or operator-
    # triggered job across both process rate limits and shared DB state; they do
    # not schedule or poll providers automatically.
    refresh_cooldown_seconds: int = 30
    refresh_global_window_seconds: int = 900
    refresh_global_max_requests: int = 10
    ingestion_timeout_seconds: float = 20.0
    ingestion_max_retries: int = 1
    # Satellite catalog discovery (Phase 2A). The provider is disabled by
    # default. Enabling the Copernicus adapter requires server-side OAuth
    # client credentials; it never performs a download or raster processing.
    satellite_provider: str = "disabled"
    satellite_catalog_url: str = (
        "https://sh.dataspace.copernicus.eu/catalog/v1/search"
    )
    satellite_token_url: str = (
        "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/"
        "protocol/openid-connect/token"
    )
    satellite_client_id: str = field(default="", repr=False)
    satellite_client_secret: str = field(default="", repr=False)
    satellite_timeout_seconds: float = 20.0
    satellite_max_results: int = 100
    # CDSE download transport (Phase 4B Step 4). Requires valid OAuth credentials.
    # The transport uses the CDSE OData API to download product assets.
    satellite_cdse_odata_url: str = (
        "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
    )
    satellite_cdse_download_timeout_seconds: float = 600.0
    satellite_cdse_chunk_size: int = 1024 * 1024
    satellite_cdse_max_retries: int = 3
    # ASF public catalog discovery (Phase 2B.2B). No credential is involved:
    # ASF download authentication is a separate, unimplemented capability.
    satellite_asf_catalog_url: str = (
        "https://api.daac.asf.alaska.edu/services/search/param"
    )
    satellite_asf_timeout_seconds: float = 20.0
    # Microsoft Planetary Computer public STAC search (Phase 2B.2C). Anonymous
    # discovery only: no SAS signing, asset access, or download is configured.
    satellite_mpc_catalog_url: str = (
        "https://planetarycomputer.microsoft.com/api/stac/v1"
    )
    satellite_mpc_sas_url: str = (
        "https://planetarycomputer.microsoft.com/api/sas/v1/token"
    )
    satellite_mpc_timeout_seconds: float = 20.0
    # Two explicit operator decisions, separate from configuration
    # completeness. Neither triggers a request by itself. Authentication
    # testing is gated by its own flag so verifying credentials never implies
    # permission to search the catalog. Both default to not authorized.
    satellite_live_auth_authorized: bool = False
    satellite_live_discovery_authorized: bool = False
    rate_limit_satellite_requests: int = 10
    # Phase 3 satellite storage. The quota is logical; the reserve is enforced
    # against the target volume's actual free space. No download is enabled by
    # these settings alone, and no path outside the approved root is used.
    storage_enabled: bool = True
    storage_root: str = r"F:\RESQNET-DATA"
    storage_quota_bytes: int = 20 * GIB
    storage_reserve_bytes: int = 10 * GIB
    storage_max_product_bytes: int = 3 * GIB
    storage_work_cap_bytes: int = 12 * GIB
    storage_max_concurrent_downloads: int = 1
    storage_download_stale_after_minutes: int = 60
    storage_incoming_retention_hours: int = 24
    storage_raw_retention_hours: int = 168
    storage_derived_retention_days: int = 30
    storage_output_retention_days: int = 90
    storage_quarantine_retention_days: int = 30
    storage_trash_retention_days: int = 7
    # Phase 7.3 GeoAlert & Notification System.
    notifications_enabled: bool = False
    notification_provider: str = "mock"  # "mock", "twilio", "fcm", "multi"
    twilio_account_sid: str = field(default="", repr=False)
    twilio_auth_token: str = field(default="", repr=False)
    twilio_from_number: str = ""
    fcm_project_id: str = ""
    fcm_credentials_path: str = field(default="", repr=False)
    rate_limit_alert_requests: int = 15
    # Phase 2 Flood Intelligence thresholds (heuristic advisory; never auto-sends notifications).
    rate_limit_flood_assess_requests: int = 30
    flood_alert_high_threshold: float = 0.50
    flood_alert_critical_threshold: float = 0.75
    flood_alert_min_confidence: float = 0.45
    flood_alert_dedupe_minutes: int = 60
    # Phase 4 Safe Routing & Emergency Route Planning (disabled by default;
    # operator must explicitly configure OSRM or OpenRouteService server-side).
    routing_provider: str = "disabled"
    routing_base_url: str = ""
    routing_api_key: str = field(default="", repr=False)
    routing_timeout_seconds: float = 10.0
    routing_max_alternatives: int = 3
    routing_max_waypoints: int = 5
    rate_limit_routing_requests: int = 20

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @classmethod
    def from_environment(
        cls, *, require_complete_satellite_credentials: bool = True
    ) -> "Settings":
        """Build settings from the environment.

        Application startup keeps the default fail-closed behavior for an
        enabled CDSE provider. The offline preflight passes ``False`` so it can
        report incomplete configuration instead of raising before diagnosis.
        """
        load_backend_env()
        environment = os.getenv("RESQNET_ENV", "development").lower()
        database_url = os.getenv("RESQNET_DATABASE_URL")
        if not database_url:
            if environment == "production":
                raise RuntimeError("RESQNET_DATABASE_URL is required in production.")
            database_url = LOCAL_SQLITE_URL
        database_url = _normalize_database_url(database_url)

        token_secret = os.getenv("RESQNET_TOKEN_SECRET")
        if not token_secret:
            if environment == "production":
                raise RuntimeError("RESQNET_TOKEN_SECRET is required in production.")
            token_secret = secrets.token_urlsafe(48)

        origins = _parse_cors_origins(os.getenv("RESQNET_CORS_ORIGINS", ""), environment)
        seed_value = os.getenv("RESQNET_SEED_DEMO_DATA", "true").lower()
        seed_demo_data = seed_value in {"1", "true", "yes"}
        if environment == "production" and seed_demo_data:
            raise RuntimeError("RESQNET_SEED_DEMO_DATA must be false in production.")

        weather_timeout_seconds = float(os.getenv("RESQNET_WEATHER_TIMEOUT_SECONDS", "5"))
        weather_stale_after_minutes = int(os.getenv("RESQNET_WEATHER_STALE_AFTER_MINUTES", "60"))
        if weather_timeout_seconds <= 0 or weather_stale_after_minutes <= 0:
            raise RuntimeError("Weather timeout and stale thresholds must be positive.")

        incident_evidence_max_bytes = _env_int(
            "RESQNET_EVIDENCE_MAX_BYTES", 5 * 1024 * 1024, 1024
        )
        if incident_evidence_max_bytes > 20 * 1024 * 1024:
            raise RuntimeError(
                "RESQNET_EVIDENCE_MAX_BYTES must be at most 20 MiB."
            )

        ingestion_timeout_seconds = float(
            os.getenv("RESQNET_INGESTION_TIMEOUT_SECONDS", "20")
        )
        ingestion_max_retries = _env_int("RESQNET_INGESTION_MAX_RETRIES", 1, 0)
        if ingestion_timeout_seconds <= 0:
            raise RuntimeError("RESQNET_INGESTION_TIMEOUT_SECONDS must be positive.")
        if ingestion_max_retries > 5:
            raise RuntimeError("RESQNET_INGESTION_MAX_RETRIES must be at most 5.")

        satellite_provider = os.getenv(
            "RESQNET_SATELLITE_PROVIDER", "disabled"
        ).strip().lower()
        if satellite_provider not in {"disabled", "copernicus_cdse", "asf", "mpc"}:
            raise RuntimeError(
                "RESQNET_SATELLITE_PROVIDER must be disabled, copernicus_cdse, "
                "asf, or mpc."
            )
        satellite_client_id = os.getenv("RESQNET_COPERNICUS_CLIENT_ID", "").strip()
        satellite_client_secret = os.getenv(
            "RESQNET_COPERNICUS_CLIENT_SECRET", ""
        ).strip()
        if (
            require_complete_satellite_credentials
            and satellite_provider == "copernicus_cdse"
            and (not satellite_client_id or not satellite_client_secret)
        ):
            raise RuntimeError(
                "Copernicus discovery requires RESQNET_COPERNICUS_CLIENT_ID and "
                "RESQNET_COPERNICUS_CLIENT_SECRET."
            )
        satellite_timeout_seconds = float(
            os.getenv("RESQNET_SATELLITE_TIMEOUT_SECONDS", "20")
        )
        if satellite_timeout_seconds <= 0:
            raise RuntimeError("RESQNET_SATELLITE_TIMEOUT_SECONDS must be positive.")
        satellite_max_results = _env_int("RESQNET_SATELLITE_MAX_RESULTS", 100, 1)
        if satellite_max_results > 200:
            raise RuntimeError("RESQNET_SATELLITE_MAX_RESULTS must be at most 200.")
        satellite_asf_catalog_url = os.getenv(
            "RESQNET_ASF_CATALOG_URL",
            "https://api.daac.asf.alaska.edu/services/search/param",
        ).strip()
        if not satellite_asf_catalog_url:
            raise RuntimeError("RESQNET_ASF_CATALOG_URL must not be empty.")
        satellite_asf_timeout_seconds = float(
            os.getenv("RESQNET_ASF_TIMEOUT_SECONDS", "20")
        )
        if satellite_asf_timeout_seconds <= 0:
            raise RuntimeError("RESQNET_ASF_TIMEOUT_SECONDS must be positive.")
        satellite_mpc_catalog_url = os.getenv(
            "RESQNET_MPC_CATALOG_URL",
            "https://planetarycomputer.microsoft.com/api/stac/v1",
        ).strip()
        if not satellite_mpc_catalog_url:
            raise RuntimeError("RESQNET_MPC_CATALOG_URL must not be empty.")
        satellite_mpc_sas_url = os.getenv(
            "RESQNET_MPC_SAS_URL",
            "https://planetarycomputer.microsoft.com/api/sas/v1/token",
        ).strip() or "https://planetarycomputer.microsoft.com/api/sas/v1/token"
        satellite_mpc_timeout_seconds = float(
            os.getenv("RESQNET_MPC_TIMEOUT_SECONDS", "20")
        )
        if satellite_mpc_timeout_seconds <= 0:
            raise RuntimeError("RESQNET_MPC_TIMEOUT_SECONDS must be positive.")

        satellite_cdse_odata_url = os.getenv(
            "RESQNET_CDSE_ODATA_URL",
            "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
        ).strip()
        if not satellite_cdse_odata_url:
            raise RuntimeError("RESQNET_CDSE_ODATA_URL must not be empty.")
        satellite_cdse_download_timeout_seconds = float(
            os.getenv("RESQNET_CDSE_DOWNLOAD_TIMEOUT_SECONDS", "600")
        )
        if satellite_cdse_download_timeout_seconds <= 0:
            raise RuntimeError("RESQNET_CDSE_DOWNLOAD_TIMEOUT_SECONDS must be positive.")
        satellite_cdse_chunk_size = _env_int("RESQNET_CDSE_CHUNK_SIZE", 1024 * 1024, 1)
        if satellite_cdse_chunk_size <= 0:
            raise RuntimeError("RESQNET_CDSE_CHUNK_SIZE must be positive.")
        satellite_cdse_max_retries = _env_int("RESQNET_CDSE_MAX_RETRIES", 3, 0)
        if satellite_cdse_max_retries > 10:
            raise RuntimeError("RESQNET_CDSE_MAX_RETRIES must be at most 10.")

        routing_provider = os.getenv("RESQNET_ROUTING_PROVIDER", "disabled").strip().lower()
        if routing_provider not in {"disabled", "osrm", "openrouteservice"}:
            raise RuntimeError(
                "RESQNET_ROUTING_PROVIDER must be disabled, osrm, or openrouteservice."
            )
        routing_base_url = os.getenv("RESQNET_ROUTING_BASE_URL", "").strip().rstrip("/")
        if routing_base_url:
            parsed_routing = urlparse(routing_base_url)
            if parsed_routing.scheme not in {"http", "https"} or not parsed_routing.netloc:
                raise RuntimeError("RESQNET_ROUTING_BASE_URL must be an HTTP(S) URL.")
        routing_api_key = os.getenv("RESQNET_ROUTING_API_KEY", "").strip()
        routing_timeout_seconds = float(os.getenv("RESQNET_ROUTING_TIMEOUT_SECONDS", "10"))
        if routing_timeout_seconds <= 0:
            raise RuntimeError("RESQNET_ROUTING_TIMEOUT_SECONDS must be positive.")
        routing_max_alternatives = _env_int("RESQNET_ROUTING_MAX_ALTERNATIVES", 3, 1)
        if routing_max_alternatives > 5:
            raise RuntimeError("RESQNET_ROUTING_MAX_ALTERNATIVES must be at most 5.")
        routing_max_waypoints = _env_int("RESQNET_ROUTING_MAX_WAYPOINTS", 5, 2)
        if routing_max_waypoints > 10:
            raise RuntimeError("RESQNET_ROUTING_MAX_WAYPOINTS must be at most 10.")

        storage_enabled = _env_flag("RESQNET_STORAGE_ENABLED", True)
        storage_root = _storage_root_from_environment()
        storage_quota_bytes = _env_int("RESQNET_STORAGE_QUOTA_GIB", 20, 1) * GIB
        storage_reserve_bytes = _env_int("RESQNET_STORAGE_RESERVE_GIB", 10, 0) * GIB
        storage_max_product_bytes = (
            _env_int("RESQNET_STORAGE_MAX_PRODUCT_GIB", 3, 1) * GIB
        )
        storage_work_cap_bytes = _env_int("RESQNET_STORAGE_WORK_GIB", 12, 1) * GIB
        if storage_max_product_bytes > storage_quota_bytes:
            raise RuntimeError(
                "RESQNET_STORAGE_MAX_PRODUCT_GIB cannot exceed the storage quota."
            )
        if storage_work_cap_bytes > storage_quota_bytes:
            raise RuntimeError(
                "RESQNET_STORAGE_WORK_GIB cannot exceed the storage quota."
            )
        storage_max_concurrent_downloads = _env_int(
            "RESQNET_STORAGE_MAX_CONCURRENT_DOWNLOADS", 1, 1
        )
        if storage_max_concurrent_downloads > 1:
            raise RuntimeError(
                "Phase 3 permits at most one concurrent satellite download."
            )

        return cls(
            app_name="RESQNET AI Local Demo API",
            environment=environment,
            database_url=database_url,
            token_secret=token_secret,
            token_ttl_minutes=int(os.getenv("RESQNET_TOKEN_TTL_MINUTES", "60")),
            cors_origins=origins,
            seed_demo_data=seed_demo_data,
            demo_password=os.getenv("RESQNET_DEMO_PASSWORD", "demo-passphrase-2026"),
            demo_auto_login=_env_flag(
                "RESQNET_DEMO_AUTO_LOGIN", environment in {"development", "test"}
            ),
            weather_provider=os.getenv("RESQNET_WEATHER_PROVIDER", "open_meteo").strip().lower(),
            weather_base_url=os.getenv(
                "RESQNET_WEATHER_BASE_URL", "https://api.open-meteo.com/v1/forecast"
            ).strip(),
            weather_timeout_seconds=weather_timeout_seconds,
            weather_stale_after_minutes=weather_stale_after_minutes,
            weather_cache_ttl_seconds=_env_int("RESQNET_WEATHER_CACHE_TTL_SECONDS", 60, 0),
            weather_cache_max_entries=_env_int("RESQNET_WEATHER_CACHE_MAX_ENTRIES", 128, 0),
            weather_api_key=os.getenv("WEATHER_API_KEY", "").strip(),
            rate_limit_enabled=_env_flag("RESQNET_RATE_LIMIT_ENABLED", True),
            rate_limit_window_seconds=_env_int("RESQNET_RATE_LIMIT_WINDOW_SECONDS", 60, 1),
            rate_limit_default_requests=_env_int("RESQNET_RATE_LIMIT_DEFAULT_REQUESTS", 240, 1),
            rate_limit_auth_requests=_env_int("RESQNET_RATE_LIMIT_AUTH_REQUESTS", 10, 1),
            rate_limit_incident_create_requests=_env_int(
                "RESQNET_RATE_LIMIT_INCIDENT_CREATE_REQUESTS", 20, 1
            ),
            rate_limit_weather_requests=_env_int("RESQNET_RATE_LIMIT_WEATHER_REQUESTS", 30, 1),
            rate_limit_refresh_requests=_env_int(
                "RESQNET_RATE_LIMIT_REFRESH_REQUESTS", 3, 1
            ),
            rate_limit_refresh_read_requests=_env_int(
                "RESQNET_RATE_LIMIT_REFRESH_READ_REQUESTS", 60, 1
            ),
            rate_limit_max_clients=_env_int("RESQNET_RATE_LIMIT_MAX_CLIENTS", 4096, 1),
            max_request_bytes=_env_int("RESQNET_MAX_REQUEST_BYTES", 1_048_576, 1),
            refresh_body_max_bytes=_env_int(
                "RESQNET_REFRESH_BODY_MAX_BYTES", 4_096, 64
            ),
            incident_evidence_max_bytes=incident_evidence_max_bytes,
            rate_limit_incident_evidence_requests=_env_int(
                "RESQNET_RATE_LIMIT_INCIDENT_EVIDENCE_REQUESTS", 12, 1
            ),
            refresh_cooldown_seconds=_env_int(
                "RESQNET_REFRESH_COOLDOWN_SECONDS", 30, 0
            ),
            refresh_global_window_seconds=_env_int(
                "RESQNET_REFRESH_GLOBAL_WINDOW_SECONDS", 900, 1
            ),
            refresh_global_max_requests=_env_int(
                "RESQNET_REFRESH_GLOBAL_MAX_REQUESTS", 10, 0
            ),
            ingestion_timeout_seconds=ingestion_timeout_seconds,
            ingestion_max_retries=ingestion_max_retries,
            satellite_provider=satellite_provider,
            satellite_catalog_url=os.getenv(
                "RESQNET_SATELLITE_CATALOG_URL",
                "https://sh.dataspace.copernicus.eu/catalog/v1/search",
            ).strip(),
            satellite_token_url=os.getenv(
                "RESQNET_SATELLITE_TOKEN_URL",
                "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/"
                "protocol/openid-connect/token",
            ).strip(),
            satellite_client_id=satellite_client_id,
            satellite_client_secret=satellite_client_secret,
            satellite_timeout_seconds=satellite_timeout_seconds,
            satellite_max_results=satellite_max_results,
            satellite_asf_catalog_url=satellite_asf_catalog_url,
            satellite_asf_timeout_seconds=satellite_asf_timeout_seconds,
            satellite_mpc_catalog_url=satellite_mpc_catalog_url,
            satellite_mpc_sas_url=satellite_mpc_sas_url,
            satellite_mpc_timeout_seconds=satellite_mpc_timeout_seconds,
            satellite_cdse_odata_url=satellite_cdse_odata_url,
            satellite_cdse_download_timeout_seconds=satellite_cdse_download_timeout_seconds,
            satellite_cdse_chunk_size=satellite_cdse_chunk_size,
            satellite_cdse_max_retries=satellite_cdse_max_retries,
            satellite_live_auth_authorized=_env_flag(
                "RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED", False
            ),
            satellite_live_discovery_authorized=_env_flag(
                "RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED", False
            ),
            rate_limit_satellite_requests=_env_int(
                "RESQNET_RATE_LIMIT_SATELLITE_REQUESTS", 10, 1
            ),
            storage_enabled=storage_enabled,
            storage_root=storage_root,
            storage_quota_bytes=storage_quota_bytes,
            storage_reserve_bytes=storage_reserve_bytes,
            storage_max_product_bytes=storage_max_product_bytes,
            storage_work_cap_bytes=storage_work_cap_bytes,
            storage_max_concurrent_downloads=storage_max_concurrent_downloads,
            storage_download_stale_after_minutes=_env_int(
                "RESQNET_STORAGE_DOWNLOAD_STALE_AFTER_MINUTES", 60, 1
            ),
            storage_incoming_retention_hours=_env_int(
                "RESQNET_STORAGE_INCOMING_RETENTION_HOURS", 24, 0
            ),
            storage_raw_retention_hours=_env_int(
                "RESQNET_STORAGE_RAW_RETENTION_HOURS", 168, 0
            ),
            storage_derived_retention_days=_env_int(
                "RESQNET_STORAGE_DERIVED_RETENTION_DAYS", 30, 0
            ),
            storage_output_retention_days=_env_int(
                "RESQNET_STORAGE_OUTPUT_RETENTION_DAYS", 90, 0
            ),
            storage_quarantine_retention_days=_env_int(
                "RESQNET_STORAGE_QUARANTINE_RETENTION_DAYS", 30, 0
            ),
            storage_trash_retention_days=_env_int(
                "RESQNET_STORAGE_TRASH_RETENTION_DAYS", 7, 0
            ),
            notifications_enabled=_env_flag("RESQNET_NOTIFICATIONS_ENABLED", False),
            notification_provider=os.getenv("RESQNET_NOTIFICATION_PROVIDER", "mock").strip().lower(),
            twilio_account_sid=os.getenv("RESQNET_TWILIO_ACCOUNT_SID", "").strip(),
            twilio_auth_token=os.getenv("RESQNET_TWILIO_AUTH_TOKEN", "").strip(),
            twilio_from_number=os.getenv("RESQNET_TWILIO_FROM_NUMBER", "").strip(),
            fcm_project_id=os.getenv("RESQNET_FCM_PROJECT_ID", "").strip(),
            fcm_credentials_path=os.getenv("RESQNET_FCM_CREDENTIALS_PATH", "").strip(),
            rate_limit_alert_requests=_env_int("RESQNET_RATE_LIMIT_ALERT_REQUESTS", 15, 1),
            rate_limit_flood_assess_requests=_env_int(
                "RESQNET_RATE_LIMIT_FLOOD_ASSESS_REQUESTS", 30, 1
            ),
            flood_alert_high_threshold=float(
                os.getenv("RESQNET_FLOOD_ALERT_HIGH_THRESHOLD", "0.50")
            ),
            flood_alert_critical_threshold=float(
                os.getenv("RESQNET_FLOOD_ALERT_CRITICAL_THRESHOLD", "0.75")
            ),
            flood_alert_min_confidence=float(
                os.getenv("RESQNET_FLOOD_ALERT_MIN_CONFIDENCE", "0.45")
            ),
            flood_alert_dedupe_minutes=_env_int(
                "RESQNET_FLOOD_ALERT_DEDUPE_MINUTES", 60, 1
            ),
            routing_provider=routing_provider,
            routing_base_url=routing_base_url,
            routing_api_key=routing_api_key,
            routing_timeout_seconds=routing_timeout_seconds,
            routing_max_alternatives=routing_max_alternatives,
            routing_max_waypoints=routing_max_waypoints,
            rate_limit_routing_requests=_env_int(
                "RESQNET_RATE_LIMIT_ROUTING_REQUESTS", 20, 1
            ),
        )
