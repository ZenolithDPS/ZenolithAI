"""API integration tests for teacher endpoints (mocked service, no 27B model load)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.teacher_service import TeacherService, get_teacher_service


class _MockService:
    """Stand-in for TeacherService used by API tests."""

    def __init__(self):
        self.status_return = {
            "backend_available": True,
            "model_file_available": True,
            "model_loaded": False,
            "load_error": None,
            "model_identifier": "/path/to/teacher.gguf",
            "config": {"ctx_len": 8192, "n_gpu_layers": 0, "n_threads": 8, "temperature": 0.7},
            "inference_in_progress": False,
        }
        self.load_return = {
            "success": True,
            "loaded": True,
            "error": None,
            "message": "loaded",
        }
        self.generate_return = {
            "text": "api reply",
            "success": True,
            "error": None,
            "usage": {"prompt_tokens": 3, "completion_tokens": 7, "total_tokens": 10},
        }
        self.unload_return = {
            "success": True,
            "loaded": False,
            "error": None,
            "message": "unloaded",
        }
        self.calls = []

    def status(self):
        self.calls.append(("status",))
        return dict(self.status_return)

    def load(self):
        self.calls.append(("load",))
        return dict(self.load_return)

    def generate(self, prompt, **kwargs):
        self.calls.append(("generate", prompt, kwargs))
        return dict(self.generate_return)

    def unload(self):
        self.calls.append(("unload",))
        return dict(self.unload_return)


class _AuthedTestClient(TestClient):
    def request(self, method, url, **kwargs):
        headers = dict(kwargs.pop("headers", None) or {})
        headers.setdefault("Authorization", "Bearer test-token")
        return super().request(method, url, headers=headers, **kwargs)


@pytest.fixture
def mock_service():
    return _MockService()


@pytest.fixture
def client(tmp_path, monkeypatch, mock_service):
    monkeypatch.setenv("ZENOLITH_HOME", str(tmp_path))
    monkeypatch.setenv("ZENOLITH_API_TOKEN", "test-token")
    monkeypatch.setenv("ZENOLITH_DISABLE_OLLAMA", "1")
    monkeypatch.setenv("ZENOLITH_DISABLE_BROWSER", "1")
    monkeypatch.setenv("ZENOLITH_REQUIRE_ACCOUNT", "0")

    app = create_app(tmp_path / "zenolith.db")
    app.dependency_overrides[get_teacher_service] = lambda: mock_service
    return _AuthedTestClient(app), mock_service


# ---------------------------------------------------------------- status

def test_teacher_status(client):
    c, svc = client
    resp = c.get("/api/teacher/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["backend_available"] is True
    assert body["model_file_available"] is True
    assert body["model_loaded"] is False
    assert body["load_error"] is None
    assert "config" in body
    assert ("status",) in svc.calls


def test_teacher_status_when_not_loaded(client):
    c, svc = client
    svc.status_return["model_loaded"] = False
    svc.status_return["load_error"] = None
    resp = c.get("/api/teacher/status")
    assert resp.status_code == 200
    assert resp.json()["model_loaded"] is False


# ---------------------------------------------------------------- load

def test_teacher_load_success(client):
    c, svc = client
    resp = c.post("/api/teacher/load")
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["loaded"] is True
    assert body["error"] is None
    assert ("load",) in svc.calls


def test_teacher_load_failure(client):
    c, svc = client
    svc.load_return = {
        "success": False,
        "loaded": False,
        "error": "model file not found",
        "message": None,
    }
    resp = c.post("/api/teacher/load")
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is False
    assert body["loaded"] is False
    assert body["error"] == "model file not found"


# ---------------------------------------------------------------- generate

def test_teacher_generate_success(client):
    c, svc = client
    resp = c.post(
        "/api/teacher/generate",
        json={"prompt": "What is 2+2?", "temperature": 0.5, "max_tokens": 64},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["text"] == "api reply"
    assert body["error"] is None
    assert body["usage"]["total_tokens"] == 10
    assert svc.calls[-1][0] == "generate"
    assert svc.calls[-1][1] == "What is 2+2?"
    assert svc.calls[-1][2]["temperature"] == 0.5
    assert svc.calls[-1][2]["max_tokens"] == 64


def test_teacher_generate_with_system(client):
    c, svc = client
    resp = c.post(
        "/api/teacher/generate",
        json={"prompt": "Hello", "system": "You are a teacher"},
    )
    assert resp.status_code == 200
    _, prompt, kwargs = svc.calls[-1]
    assert prompt == "Hello"
    assert kwargs["system"] == "You are a teacher"


def test_teacher_generate_missing_prompt(client):
    c, _ = client
    resp = c.post("/api/teacher/generate", json={})
    assert resp.status_code == 422  # Pydantic validation: prompt required


def test_teacher_generate_empty_prompt(client):
    c, _ = client
    resp = c.post("/api/teacher/generate", json={"prompt": ""})
    assert resp.status_code == 422  # min_length=1


def test_teacher_generate_invalid_temperature(client):
    c, _ = client
    resp = c.post(
        "/api/teacher/generate",
        json={"prompt": "hi", "temperature": 5.0},
    )
    assert resp.status_code == 422  # le=2.0


# ---------------------------------------------------------------- unload

def test_teacher_unload_success(client):
    c, svc = client
    resp = c.post("/api/teacher/unload")
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["loaded"] is False
    assert ("unload",) in svc.calls


# ---------------------------------------------------------------- auth

def test_teacher_endpoints_require_auth(tmp_path):
    """Endpoints without the Bearer token return 401."""
    from app.main import create_app
    from fastapi.testclient import TestClient
    from app.teacher_service import get_teacher_service

    app = create_app(tmp_path / "zenolith.db")
    app.dependency_overrides[get_teacher_service] = lambda: _MockService()
    client_no_auth = TestClient(app)

    resp = client_no_auth.get("/api/teacher/status")
    assert resp.status_code == 401

    resp = client_no_auth.post("/api/teacher/load")
    assert resp.status_code == 401

    resp = client_no_auth.post("/api/teacher/generate", json={"prompt": "hi"})
    assert resp.status_code == 401

    resp = client_no_auth.post("/api/teacher/unload")
    assert resp.status_code == 401


# ---------------------------------------------------------------- service errors

def test_teacher_generate_service_error(client, monkeypatch):
    """A TeacherServiceError propagates as HTTP 500."""
    from app.teacher_service import TeacherServiceError

    c, svc = client

    def failing_generate(prompt, **kwargs):
        raise TeacherServiceError("inference crashed")

    svc.generate = failing_generate
    resp = c.post("/api/teacher/generate", json={"prompt": "hi"})
    assert resp.status_code == 500
    assert "inference crashed" in resp.json()["detail"]
