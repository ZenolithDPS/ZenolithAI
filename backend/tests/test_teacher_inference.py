"""Tests for the teacher inference module (Step 2)."""

from __future__ import annotations

from app.teacher_inference import (
    DEFAULT_CTX_LEN,
    DEFAULT_MODEL_PATH,
    DEFAULT_N_GPU_LAYERS,
    DEFAULT_N_THREADS,
    DEFAULT_TEMP,
    TeacherConfig,
    TeacherInference,
    _LLAMA_CPP_AVAILABLE,
)


def test_teacher_config_defaults():
    cfg = TeacherConfig()
    assert cfg.model_path == DEFAULT_MODEL_PATH
    assert cfg.ctx_len == DEFAULT_CTX_LEN
    assert cfg.temperature == DEFAULT_TEMP
    assert cfg.n_gpu_layers == DEFAULT_N_GPU_LAYERS
    assert cfg.n_threads == DEFAULT_N_THREADS


def test_teacher_backend_available():
    assert _LLAMA_CPP_AVAILABLE is True


def test_teacher_model_file_available():
    t = TeacherInference()
    assert t.is_model_file_available() is True


def test_teacher_is_available_structure():
    t = TeacherInference()
    status = t.is_available()
    assert "backend_available" in status
    assert "model_file_available" in status
    assert "model_loaded" in status
    assert "load_error" in status
    assert "config" in status
    assert status["backend_available"] is True
    assert status["model_file_available"] is True
    assert status["model_loaded"] is False


def test_teacher_generate_not_loaded_auto_loads_and_succeeds():
    """generate() auto-loads the model when available."""
    t = TeacherInference()
    result = t.generate("hello", max_tokens=8, temperature=0.0)
    assert result["success"] is True
    assert result["error"] is None
    assert result["text"] != ""
    assert result["usage"].get("total_tokens", 0) > 0


def test_teacher_generate_with_missing_model_returns_error():
    """generate() returns a structured error when the model file is missing."""
    bad_cfg = TeacherConfig(model_path="/nonexistent/path/to/model.gguf")
    t = TeacherInference(bad_cfg)
    result = t.generate("hello")
    assert result["success"] is False
    assert result["text"] == ""
    assert result["error"] is not None
    assert "not found" in result["error"]


def test_teacher_unload_idempotent():
    t = TeacherInference()
    t.unload()
    assert t.is_loaded is False


def test_singleton_returns_same_instance():
    from app.teacher_inference import get_teacher

    a = get_teacher()
    b = get_teacher()
    assert a is b
