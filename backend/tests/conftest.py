from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.models import Base
from app.main import create_app


DEMO_PASSWORD = "test-demo-passphrase"


def settings_for(database_path: Path) -> Settings:
    # Keep every test artifact beside the temporary database. Tests must never
    # inspect or write the configured production storage root.
    return Settings(
        app_name="RESQNET AI Test API",
        environment="test",
        database_url="sqlite:///" + database_path.as_posix(),
        token_secret="test-only-token-secret",
        token_ttl_minutes=60,
        cors_origins=("http://testserver",),
        seed_demo_data=True,
        demo_password=DEMO_PASSWORD,
        demo_auto_login=True,
        storage_root=str(database_path.parent / "test-storage"),
    )


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = settings_for(tmp_path / "resqnet-test.db")
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def demo_password() -> str:
    return DEMO_PASSWORD

