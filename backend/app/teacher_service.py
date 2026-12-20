"""Thread-safe teacher inference service for ZenolithAI.

Wraps :class:`app.teacher_inference.TeacherInference` with lifecycle
management, concurrency protection, and a single managed instance.

This module is inference-only. It does not perform training, distillation,
or any weight modification. The teacher remains independent of the student
model inference path.
"""

from __future__ import annotations

import threading
from typing import Any, Optional

from .teacher_inference import TeacherConfig, TeacherInference


class TeacherServiceError(RuntimeError):
    """Raised when the teacher service cannot complete a requested operation."""


class TeacherService:
    """Single managed teacher inference instance with concurrency protection.

    Only one teacher model can be loaded at a time. A threading lock guards
    load/unload operations, and an inference counter prevents unloading while
    generation is in progress.
    """

    def __init__(self, config: Optional[TeacherConfig] = None):
        self._config = config or TeacherConfig()
        self._teacher = TeacherInference(self._config)
        self._lock = threading.RLock()
        self._inference_count = 0
        self._inference_lock = threading.Lock()

    # ------------------------------------------------------------------ status

    def status(self) -> dict[str, Any]:
        """Return the current teacher availability and configuration."""
        with self._lock:
            base = self._teacher.is_available()
            return {
                "backend_available": base["backend_available"],
                "model_file_available": base["model_file_available"],
                "model_loaded": base["model_loaded"],
                "load_error": base["load_error"],
                "model_identifier": self._config.model_path,
                "config": base["config"],
                "inference_in_progress": self._inference_count > 0,
            }

    # ------------------------------------------------------------------- load

    def load(self) -> dict[str, Any]:
        """Load the teacher model.

        Returns a structured result dict. Duplicate loads while already loaded
        are treated as success (idempotent).
        """
        with self._lock:
            if not self._teacher.is_backend_available():
                return {
                    "success": False,
                    "loaded": False,
                    "error": "llama-cpp-python backend is not installed",
                }

            if not self._teacher.is_model_file_available():
                return {
                    "success": False,
                    "loaded": False,
                    "error": f"teacher model file not found: {self._config.model_path}",
                }

            if self._teacher.is_loaded:
                return {
                    "success": True,
                    "loaded": True,
                    "error": None,
                    "message": "teacher model already loaded",
                }

            ok = self._teacher.load()
            if ok:
                return {
                    "success": True,
                    "loaded": True,
                    "error": None,
                    "message": "teacher model loaded successfully",
                }

            return {
                "success": False,
                "loaded": False,
                "error": self._teacher.load_error or "failed to load teacher model",
            }

    # ----------------------------------------------------------------- generate

    def generate(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        top_k: Optional[int] = None,
        max_tokens: Optional[int] = None,
        stop: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Generate a completion from the teacher model.

        Increments an inference counter for the duration of generation so the
        model cannot be unloaded mid-inference.
        """
        full_prompt = prompt
        if system:
            full_prompt = f"System: {system}\nUser: {prompt}\nAssistant:"

        with self._inference_lock:
            self._inference_count += 1
        try:
            result = self._teacher.generate(
                full_prompt,
                temperature=temperature,
                top_p=top_p,
                top_k=top_k,
                max_tokens=max_tokens,
                stop=stop,
            )
        finally:
            with self._inference_lock:
                self._inference_count -= 1

        # Never expose internal filesystem paths or secrets.
        result.pop("error_detail", None)
        return result

    # ----------------------------------------------------------------- unload

    def unload(self) -> dict[str, Any]:
        """Unload the teacher model.

        Refuses to unload while inference is in progress.
        """
        with self._lock:
            if self._inference_count > 0:
                return {
                    "success": False,
                    "loaded": True,
                    "error": "cannot unload: inference in progress",
                }

            if not self._teacher.is_loaded:
                return {
                    "success": True,
                    "loaded": False,
                    "error": None,
                    "message": "teacher model not loaded",
                }

            self._teacher.unload()
            return {
                "success": True,
                "loaded": False,
                "error": None,
                "message": "teacher model unloaded",
            }

    # ------------------------------------------------------------ convenience

    @property
    def config(self) -> TeacherConfig:
        return self._config

    @property
    def is_loaded(self) -> bool:
        return self._teacher.is_loaded


# Module-level singleton for the FastAPI integration.
_service_instance: Optional[TeacherService] = None
_service_lock = threading.Lock()


def get_teacher_service() -> TeacherService:
    """Return the module-level teacher service singleton."""
    global _service_instance
    with _service_lock:
        if _service_instance is None:
            _service_instance = TeacherService()
        return _service_instance
