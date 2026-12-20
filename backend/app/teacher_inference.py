"""Teacher model inference interface for ZenolithAI.

Provides a separately testable teacher inference interface using the
designated GGUF model (hf.co/AI-conn/Huihui-Qwen3.8-27B-abliterated-GGUF:Q4_K_M).

This module is inference-only. It does not perform training, distillation,
or any weight modification. It is strictly separate from the student model
inference path (port 8788).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Import llama-cpp-python lazily so the module can be imported even
# when the package is not installed.
try:
    from llama_cpp import Llama
    _LLAMA_CPP_AVAILABLE = True
except Exception:  # noqa: BLE001
    Llama = None  # type: ignore[assignment]
    _LLAMA_CPP_AVAILABLE = False


# Default configuration (overridable via environment variables)
DEFAULT_MODEL_PATH = os.environ.get(
    "ZENOLITH_TEACHER_MODEL_PATH",
    r"C:\Users\DaeliaCyberPunk\.ollama\models\blobs\sha256-0c7cfe3060493485bb9a6a51195897b0c1d347a49929206adb9a52170183ea03",
)
DEFAULT_CTX_LEN = int(os.environ.get("ZENOLITH_TEACHER_CTX_LEN", "8192"))
DEFAULT_TEMP = float(os.environ.get("ZENOLITH_TEACHER_TEMP", "0.7"))
DEFAULT_N_GPU_LAYERS = int(os.environ.get("ZENOLITH_TEACHER_N_GPU_LAYERS", "0"))
DEFAULT_N_BATCH = int(os.environ.get("ZENOLITH_TEACHER_N_BATCH", "512"))
DEFAULT_N_THREADS = int(os.environ.get("ZENOLITH_TEACHER_N_THREADS", "8"))
DEFAULT_SEED = int(os.environ.get("ZENOLITH_TEACHER_SEED", "-1"))
DEFAULT_MAX_TOKENS = int(os.environ.get("ZENOLITH_TEACHER_MAX_TOKENS", "512"))
DEFAULT_TOP_P = float(os.environ.get("ZENOLITH_TEACHER_TOP_P", "0.95"))
DEFAULT_TOP_K = int(os.environ.get("ZENOLITH_TEACHER_TOP_K", "20"))
DEFAULT_REPEAT_PENALTY = float(os.environ.get("ZENOLITH_TEACHER_REPEAT_PENALTY", "1.0"))


@dataclass
class TeacherConfig:
    """Configuration for the teacher model inference."""

    model_path: str = DEFAULT_MODEL_PATH
    ctx_len: int = DEFAULT_CTX_LEN
    temperature: float = DEFAULT_TEMP
    n_gpu_layers: int = DEFAULT_N_GPU_LAYERS
    n_batch: int = DEFAULT_N_BATCH
    n_threads: int = DEFAULT_N_THREADS
    seed: int = DEFAULT_SEED
    max_tokens: int = DEFAULT_MAX_TOKENS
    top_p: float = DEFAULT_TOP_P
    top_k: int = DEFAULT_TOP_K
    repeat_penalty: float = DEFAULT_REPEAT_PENALTY
    verbose: bool = False


class TeacherInference:
    """Teacher model inference interface.

    Loads and serves the designated GGUF teacher model for knowledge
    extraction and data generation. Inference-only -- no training,
    distillation, or weight modification is performed here.

    The teacher is strictly separate from the student model inference
    path (port 8788). It has its own model instance, configuration,
    and lifecycle.
    """

    def __init__(self, config: TeacherConfig | None = None):
        self.config = config or TeacherConfig()
        self._llm: Any | None = None
        self._load_error: str | None = None

    @property
    def is_loaded(self) -> bool:
        return self._llm is not None

    @property
    def load_error(self) -> str | None:
        return self._load_error

    @classmethod
    def is_backend_available(cls) -> bool:
        """Whether the llama-cpp-python backend is installed."""
        return _LLAMA_CPP_AVAILABLE

    def is_model_file_available(self) -> bool:
        """Whether the teacher GGUF file exists at the configured path."""
        return Path(self.config.model_path).is_file()

    def is_available(self) -> dict[str, Any]:
        """Return availability status with diagnostic details."""
        return {
            "backend_available": self.is_backend_available(),
            "model_file_available": self.is_model_file_available(),
            "model_loaded": self.is_loaded,
            "load_error": self.load_error,
            "config": {
                "model_path": self.config.model_path,
                "ctx_len": self.config.ctx_len,
                "n_gpu_layers": self.config.n_gpu_layers,
                "n_threads": self.config.n_threads,
                "temperature": self.config.temperature,
            },
        }

    def load(self) -> bool:
        """Load the teacher model into memory.

        Returns True on success, False on failure. Load errors are
        stored in self._load_error.
        """
        if not _LLAMA_CPP_AVAILABLE:
            self._load_error = "llama-cpp-python is not installed"
            return False

        if not self.is_model_file_available():
            self._load_error = f"teacher model file not found: {self.config.model_path}"
            return False

        if self.is_loaded:
            return True

        try:
            self._llm = Llama(
                model_path=self.config.model_path,
                n_ctx=self.config.ctx_len,
                n_threads=self.config.n_threads,
                n_gpu_layers=self.config.n_gpu_layers,
                n_batch=self.config.n_batch,
                seed=self.config.seed,
                verbose=self.config.verbose,
            )
            self._load_error = None
            return True
        except Exception as exc:  # noqa: BLE001
            self._load_error = (
                f"failed to load teacher model: {type(exc).__name__}: {exc}"
            )
            self._llm = None
            return False

    def generate(
        self,
        prompt: str,
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        top_p: float | None = None,
        top_k: int | None = None,
        repeat_penalty: float | None = None,
        seed: int | None = None,
        stop: list[str] | None = None,
    ) -> dict[str, Any]:
        """Generate a completion from the teacher model.

        Returns a dict with keys:
          - text: str
          - success: bool
          - error: str | None
          - usage: dict (prompt_tokens, completion_tokens, total_tokens)
        """
        if not self.is_loaded:
            ok = self.load()
            if not ok:
                return {
                    "text": "",
                    "success": False,
                    "error": self.load_error or "teacher model not loaded",
                    "usage": {},
                }

        try:
            resp = self._llm(
                prompt,
                max_tokens=max_tokens or self.config.max_tokens,
                temperature=(
                    temperature if temperature is not None else self.config.temperature
                ),
                top_p=top_p if top_p is not None else self.config.top_p,
                top_k=top_k if top_k is not None else self.config.top_k,
                repeat_penalty=(
                    repeat_penalty
                    if repeat_penalty is not None
                    else self.config.repeat_penalty
                ),
                seed=seed if seed is not None else self.config.seed,
                stop=stop,
            )
            text = resp["choices"][0]["text"]
            usage = resp.get("usage", {})
            return {
                "text": text,
                "success": True,
                "error": None,
                "usage": {
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                    "total_tokens": usage.get("total_tokens", 0),
                },
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "text": "",
                "success": False,
                "error": f"generation failed: {type(exc).__name__}: {exc}",
                "usage": {},
            }

    def unload(self) -> None:
        """Unload the teacher model to free memory."""
        self._llm = None
        self._load_error = None


# Module-level singleton for convenience
_teacher_instance: TeacherInference | None = None


def get_teacher() -> TeacherInference:
    """Return the module-level teacher inference singleton."""
    global _teacher_instance
    if _teacher_instance is None:
        _teacher_instance = TeacherInference()
    return _teacher_instance


def teacher_available() -> dict[str, Any]:
    """Quick availability check without loading the model."""
    return get_teacher().is_available()


def teacher_generate(prompt: str, **kwargs) -> dict[str, Any]:
    """Convenience function: generate using the singleton teacher."""
    return get_teacher().generate(prompt, **kwargs)
