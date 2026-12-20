"""Unit tests for the intelligence router (mocked, no 27B model load)."""

from __future__ import annotations

import pytest

from app.intelligence_router import (
    HIGH_PROFILE,
    QUICK_PROFILE,
    IntelligenceMode,
    IntelligenceRouter,
    get_intelligence_router,
)


class _FakeTeacherService:
    """Stand-in for TeacherService."""

    def __init__(self, config=None):
        self.config = config
        self._loaded = False
        self._load_error = None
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

    def status(self):
        return {
            "backend_available": True,
            "model_file_available": True,
            "model_loaded": self._loaded,
            "load_error": self._load_error,
            "config": {},
        }

    def load(self):
        if self._load_error:
            return {"success": False, "loaded": False, "error": self._load_error}
        self._loaded = True
        self._load_error = None
        return {"success": True, "loaded": True, "error": None, "message": "loaded"}

    def generate(self, prompt, **kwargs):
        self.generate_calls.append((prompt, kwargs))
        return dict(self.generate_result)

    def unload(self):
        self._loaded = False
        self._load_error = None
        return {"success": True, "loaded": False, "error": None, "message": "unloaded"}


class _FakeUrllib:
    """Stand-in for urllib.request.urlopen for QUICK availability checks."""

    def __init__(self, ready=True, error=None):
        self.ready = ready
        self.error = error

    def __enter__(self):
        if self.error:
            raise self.error
        return SimpleNamespace(read=lambda: b'{"status": "ready"}' if self.ready else b'{"status": "not ready"}')

    def __exit__(self, *args):
        return False


@pytest.fixture
def fake_teacher_service(monkeypatch):
    """Replace TeacherService with a fake inside IntelligenceRouter."""
    fake = _FakeTeacherService()
    # Patch TeacherService constructor used inside the router
    monkeypatch.setattr("app.intelligence_router.TeacherService", lambda config=None: fake)
    return fake


@pytest.fixture
def router(fake_teacher_service):
    """Create a fresh IntelligenceRouter with mocked teacher service."""
    # Reset singleton
    import app.intelligence_router as ir
    ir._router_instance = None
    return IntelligenceRouter()


# ---------------------------------------------------------------- defaults

def test_default_mode_is_high(router):
    assert router.get_mode() == IntelligenceMode.HIGH


def test_set_mode_to_quick(router):
    result = router.set_mode(IntelligenceMode.QUICK)
    assert result["mode"] == "QUICK"
    assert router.get_mode() == IntelligenceMode.QUICK


def test_set_mode_to_high(router):
    router.set_mode(IntelligenceMode.QUICK)
    result = router.set_mode(IntelligenceMode.HIGH)
    assert result["mode"] == "HIGH"
    assert router.get_mode() == IntelligenceMode.HIGH


def test_set_mode_returns_active_model(router):
    result = router.set_mode(IntelligenceMode.HIGH)
    assert result["active_model"]["name"] == "ZenolithAI-27B"
    result = router.set_mode(IntelligenceMode.QUICK)
    assert result["active_model"]["name"] == "ZenolithAI-2B"


# ---------------------------------------------------------------- availability

def test_model_availability_teacher_backend_missing(router, monkeypatch):
    import app.intelligence_router as ir
    monkeypatch.setattr(ir._ti, "_LLAMA_CPP_AVAILABLE", False)
    avail = router.model_availability()
    assert avail["HIGH"]["available"] is False
    assert "backend" in avail["HIGH"]["error"].lower()


def test_model_availability_quick_unreachable(router, monkeypatch):
    # model_availability uses urllib internally; just verify structure.
    avail = router.model_availability()
    assert "QUICK" in avail
    assert "HIGH" in avail
    assert avail["QUICK"]["name"] == "ZenolithAI-2B"
    assert avail["HIGH"]["name"] == "ZenolithAI-27B"


def test_model_availability_structure(router):
    avail = router.model_availability()
    assert "HIGH" in avail
    assert "QUICK" in avail
    assert avail["HIGH"]["backend"] == "llama-cpp-python (CPU)"
    assert avail["QUICK"]["backend"] == "local weights server (WSL2 transformers)"


# ---------------------------------------------------------------- generate

def test_generate_routes_to_high(router, fake_teacher_service):
    fake_teacher_service._loaded = True
    result = router.generate("What is 2+2?", mode=IntelligenceMode.HIGH)
    assert result["success"] is True
    assert result["text"] == "teacher reply"
    assert result["mode"] == "HIGH"
    assert result["model"]["name"] == "ZenolithAI-27B"
    assert len(fake_teacher_service.generate_calls) == 1


def test_generate_routes_to_quick(router, monkeypatch):
    # Mock try_local_weights to return a quick reply
    import app.intelligence_router as ir
    monkeypatch.setattr(ir, "try_local_weights", lambda system, user: "quick reply")
    result = router.generate("Hello", mode=IntelligenceMode.QUICK)
    assert result["success"] is True
    assert result["text"] == "quick reply"
    assert result["mode"] == "QUICK"
    assert result["model"]["name"] == "ZenolithAI-2B"


def test_generate_quick_unreachable(router, monkeypatch):
    import app.intelligence_router as ir
    monkeypatch.setattr(ir, "try_local_weights", lambda system, user: None)
    result = router.generate("Hello", mode=IntelligenceMode.QUICK)
    assert result["success"] is False
    assert result["error"] is not None
    assert "8788" in result["error"]


def test_generate_uses_default_mode(router, fake_teacher_service):
    fake_teacher_service._loaded = True
    result = router.generate("What is 2+2?")  # no mode specified -> default HIGH
    assert result["mode"] == "HIGH"
    assert result["success"] is True


def test_generate_inference_counter(router, fake_teacher_service):
    fake_teacher_service._loaded = True
    assert router._inference_count == 0
    router.generate("test", mode=IntelligenceMode.HIGH)
    assert router._inference_count == 0  # back to 0 after generate completes


# ---------------------------------------------------------------- lifecycle

def test_unload_teacher(router, fake_teacher_service):
    fake_teacher_service._loaded = True
    result = router.unload_teacher()
    assert result["success"] is True
    assert result["loaded"] is False


def test_unload_teacher_not_loaded(router, fake_teacher_service):
    fake_teacher_service._loaded = False
    result = router.unload_teacher()
    assert result["success"] is True
    assert result["loaded"] is False


# ---------------------------------------------------------------- singleton

def test_get_intelligence_router_singleton(monkeypatch):
    import app.intelligence_router as ir
    fake = _FakeTeacherService()
    monkeypatch.setattr(ir, "TeacherService", lambda config=None: fake)
    ir._router_instance = None
    a = ir.get_intelligence_router()
    b = ir.get_intelligence_router()
    assert a is b
    ir._router_instance = None


# ---------------------------------------------------------------- profiles

def test_high_profile_settings():
    assert HIGH_PROFILE.ctx_len == 16384
    assert HIGH_PROFILE.temperature == 0.6
    assert HIGH_PROFILE.top_p == 0.90
    assert HIGH_PROFILE.top_k == 40
    assert HIGH_PROFILE.max_tokens == 4096
    assert HIGH_PROFILE.repetition_penalty == 1.05


def test_quick_profile_settings():
    assert QUICK_PROFILE.ctx_len == 4096
    assert QUICK_PROFILE.temperature == 0.7
    assert QUICK_PROFILE.top_p == 0.85
    assert QUICK_PROFILE.top_k == 30
    assert QUICK_PROFILE.max_tokens == 512
    assert QUICK_PROFILE.repetition_penalty == 1.0
