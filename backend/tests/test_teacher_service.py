"""Unit tests for the teacher inference service (mocked, no 27B model load)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.teacher_service import TeacherService, TeacherServiceError


class _FakeTeacher:
    """Stand-in for TeacherInference that records calls."""

    def __init__(self, config=None):
        self.config = config
        self._loaded = False
        self._load_error = None
        self.backend_available = True
        self.model_file_available = True
        self.generate_calls = []
        self.generate_result = {
            "text": "teacher reply",
            "success": True,
            "error": None,
            "usage": {"prompt_tokens": 5, "completion_tokens": 10, "total_tokens": 15},
        }

    @property
    def is_loaded(self):
        return self._loaded

    @property
    def load_error(self):
        return self._load_error

    def is_backend_available(self):
        return self.backend_available

    def is_model_file_available(self):
        return self.model_file_available

    def is_available(self):
        return {
            "backend_available": self.backend_available,
            "model_file_available": self.model_file_available,
            "model_loaded": self._loaded,
            "load_error": self._load_error,
            "config": {
                "model_path": str(self.config.model_path) if self.config else "",
                "ctx_len": self.config.ctx_len if self.config else 8192,
                "n_gpu_layers": self.config.n_gpu_layers if self.config else 0,
                "n_threads": self.config.n_threads if self.config else 8,
                "temperature": self.config.temperature if self.config else 0.7,
            },
        }

    def load(self):
        if self._load_error:
            return False
        self._loaded = True
        self._load_error = None
        return True

    def generate(self, prompt, **kwargs):
        # Mirror TeacherInference.generate(): auto-load when not loaded.
        if not self._loaded:
            ok = self.load()
            if not ok:
                return {
                    "text": "",
                    "success": False,
                    "error": self._load_error or "teacher model not loaded",
                    "usage": {},
                }
        self.generate_calls.append((prompt, kwargs))
        return dict(self.generate_result)

    def unload(self):
        self._loaded = False
        self._load_error = None


@pytest.fixture
def fake_teacher(monkeypatch):
    """Replace TeacherInference with a fake inside TeacherService."""
    fake = _FakeTeacher()
    monkeypatch.setattr("app.teacher_service.TeacherInference", lambda config=None: fake)
    return fake


@pytest.fixture
def service(fake_teacher):
    return TeacherService()


# ---------------------------------------------------------------- status

def test_status_backend_unavailable(service, fake_teacher, monkeypatch):
    fake_teacher.backend_available = False
    status = service.status()
    assert status["backend_available"] is False
    assert status["model_loaded"] is False


def test_status_model_file_missing(service, fake_teacher):
    fake_teacher.model_file_available = False
    status = service.status()
    assert status["model_file_available"] is False
    assert status["model_loaded"] is False


def test_status_loaded(service, fake_teacher):
    fake_teacher._loaded = True
    status = service.status()
    assert status["model_loaded"] is True
    assert status["model_identifier"] == service.config.model_path
    assert "config" in status


# ---------------------------------------------------------------- load

def test_load_success(service, fake_teacher):
    result = service.load()
    assert result["success"] is True
    assert result["loaded"] is True
    assert result["error"] is None


def test_load_backend_unavailable(service, fake_teacher):
    fake_teacher.backend_available = False
    result = service.load()
    assert result["success"] is False
    assert result["loaded"] is False
    assert "backend" in result["error"].lower()


def test_load_model_file_missing(service, fake_teacher):
    fake_teacher.model_file_available = False
    result = service.load()
    assert result["success"] is False
    assert result["loaded"] is False
    assert "not found" in result["error"].lower()


def test_load_failure(service, fake_teacher):
    fake_teacher._load_error = "simulated load failure"
    result = service.load()
    assert result["success"] is False
    assert result["loaded"] is False
    assert result["error"] == "simulated load failure"


def test_load_duplicate_is_idempotent(service, fake_teacher):
    first = service.load()
    assert first["success"] is True
    second = service.load()
    assert second["success"] is True
    assert second["loaded"] is True
    assert fake_teacher._loaded is True


# ---------------------------------------------------------------- generate

def test_generate_success(service, fake_teacher):
    fake_teacher._loaded = True
    result = service.generate("What is 2+2?")
    assert result["success"] is True
    assert result["text"] == "teacher reply"
    assert result["error"] is None
    assert result["usage"]["total_tokens"] == 15


def test_generate_with_system(service, fake_teacher):
    fake_teacher._loaded = True
    result = service.generate("Hello", system="You are helpful")
    prompt, kwargs = fake_teacher.generate_calls[-1]
    assert "System: You are helpful" in prompt
    assert "User: Hello" in prompt


def test_generate_passes_parameters(service, fake_teacher):
    fake_teacher._loaded = True
    service.generate(
        "prompt",
        temperature=0.5,
        top_p=0.9,
        top_k=40,
        max_tokens=128,
    )
    _, kwargs = fake_teacher.generate_calls[-1]
    assert kwargs["temperature"] == 0.5
    assert kwargs["top_p"] == 0.9
    assert kwargs["top_k"] == 40
    assert kwargs["max_tokens"] == 128


def test_generate_not_loaded_attempts_load(service, fake_teacher):
    """generate() auto-loads when the model is not yet loaded."""
    result = service.generate("hello")
    assert result["success"] is True
    assert fake_teacher._loaded is True


def test_generate_load_failure_returns_error(service, fake_teacher):
    fake_teacher._load_error = "cannot load"
    result = service.generate("hello")
    assert result["success"] is False
    assert result["text"] == ""
    assert result["error"] is not None


def test_generate_inference_exception(service, fake_teacher):
    fake_teacher._loaded = True
    fake_teacher.generate_result = {
        "text": "",
        "success": False,
        "error": "generation failed: simulated",
        "usage": {},
    }
    result = service.generate("hello")
    assert result["success"] is False
    assert "simulated" in result["error"]


# ---------------------------------------------------------------- unload

def test_unload_success(service, fake_teacher):
    fake_teacher._loaded = True
    result = service.unload()
    assert result["success"] is True
    assert result["loaded"] is False
    assert fake_teacher._loaded is False


def test_unload_not_loaded(service, fake_teacher):
    fake_teacher._loaded = False
    result = service.unload()
    assert result["success"] is True
    assert result["loaded"] is False


def test_unload_refused_during_inference(service, fake_teacher, monkeypatch):
    fake_teacher._loaded = True
    # Simulate inference in progress by incrementing the counter directly.
    service._inference_count = 1
    result = service.unload()
    assert result["success"] is False
    assert result["loaded"] is True
    assert "inference" in result["error"].lower()


# ---------------------------------------------------------------- concurrency

def test_inference_count_decrements_after_generate(service, fake_teacher):
    fake_teacher._loaded = True
    assert service._inference_count == 0
    service.generate("hello")
    assert service._inference_count == 0


def test_concurrent_generate_increments_decrements(service, fake_teacher):
    import threading

    fake_teacher._loaded = True
    errors = []

    def worker():
        try:
            for _ in range(5):
                service.generate("concurrent test")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert service._inference_count == 0


# ---------------------------------------------------------------- lifecycle

def test_service_is_optional_at_startup(monkeypatch):
    """Creating a TeacherService should not fail when backend is unavailable."""
    fake = _FakeTeacher()
    fake.backend_available = False
    monkeypatch.setattr("app.teacher_service.TeacherInference", lambda config=None: fake)
    svc = TeacherService()
    status = svc.status()
    assert status["backend_available"] is False
    assert status["model_loaded"] is False


def test_get_teacher_service_singleton(monkeypatch):
    import app.teacher_service as ts

    fake = _FakeTeacher()
    monkeypatch.setattr(ts, "TeacherInference", lambda config=None: fake)
    # Reset singleton
    ts._service_instance = None
    a = ts.get_teacher_service()
    b = ts.get_teacher_service()
    assert a is b
    ts._service_instance = None


def test_no_internal_paths_exposed(service, fake_teacher):
    fake_teacher._loaded = True
    fake_teacher.generate_result = {
        "text": "reply",
        "success": True,
        "error": None,
        "usage": {},
        "error_detail": "/secret/path/model.gguf",
    }
    result = service.generate("hello")
    assert "error_detail" not in result
    assert result["success"] is True
