import os

import pytest
from fastapi.testclient import TestClient

os.environ["ZENOLITH_DISABLE_OLLAMA"] = "1"

from app.main import create_app  # noqa: E402


class AuthedClient(TestClient):
    def request(self, method, url, **kwargs):
        headers = dict(kwargs.pop("headers", None) or {})
        headers.setdefault("Authorization", "Bearer test-token")
        return super().request(method, url, headers=headers, **kwargs)


@pytest.fixture(autouse=True)
def zenolith_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ZENOLITH_HOME", str(tmp_path))
    monkeypatch.setenv("ZENOLITH_API_TOKEN", "test-token")
    monkeypatch.setenv("ZENOLITH_DISABLE_OLLAMA", "1")
    monkeypatch.setenv("ZENOLITH_DISABLE_BROWSER", "1")
    monkeypatch.setenv("ZENOLITH_REQUIRE_ACCOUNT", "0")


@pytest.fixture
def client(tmp_path):
    return AuthedClient(create_app(tmp_path / "zenolith.db"))


def outside_quiet_hours(conn) -> None:
    """Save a one-minute noon window so another hold can be seen at night."""
    from app.runtime import set_quiet_hours

    set_quiet_hours(conn, "12:00", "12:01", "America/New_York")
