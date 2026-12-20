"""Centralized intelligence orchestration layer for ZenolithAI.

Provides unified routing between two independent inference engines:

  * HIGH  — 27B Qwen GGUF Q4_K_M teacher model (llama-cpp-python, CPU)
  * QUICK — 2B Qwen merged student model (local weights server, port 8788)

Both engines operate under one ZenolithAI identity: shared personality,
shared conversation context contract, shared application-level rules.

This module is inference-only. It does not perform training, distillation,
dataset generation, or model modification.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from . import teacher_inference as _ti
from .teacher_service import TeacherService
from .personality import load_personality, personality_system_suffix
from .runtime_grounding import (
    MODEL_FIRST_SYSTEM,
)
from .companion import try_local_weights, _model_user_prompt


# --------------------------------------------------------------------------- modes

class IntelligenceMode(str, Enum):
    HIGH = "HIGH"
    QUICK = "QUICK"


# --------------------------------------------------------------------------- generation profiles

@dataclass
class GenerationProfile:
    ctx_len: int
    temperature: float
    top_p: float
    top_k: int
    max_tokens: int
    repetition_penalty: float
    streaming: bool


HIGH_PROFILE = GenerationProfile(
    ctx_len=16384,
    temperature=0.6,
    top_p=0.90,
    top_k=40,
    max_tokens=4096,
    repetition_penalty=1.05,
    streaming=True,
)

QUICK_PROFILE = GenerationProfile(
    ctx_len=4096,
    temperature=0.7,
    top_p=0.85,
    top_k=30,
    max_tokens=512,
    repetition_penalty=1.0,
    streaming=True,
)


# --------------------------------------------------------------------------- model info

MODEL_HIGH = {
    "mode": "HIGH",
    "name": "ZenolithAI-27B",
    "model_id": "Qwen3.8-27B-abliterated-GGUF:Q4_K_M",
    "backend": "llama-cpp-python (CPU)",
    "description": "Primary high-capability inference engine for complex reasoning.",
    "quantization": "Q4_K_M",
    "approx_size_gb": 16.5,
}

MODEL_QUICK = {
    "mode": "QUICK",
    "name": "ZenolithAI-2B",
    "model_id": "zenolith-lora-2b-dev:merged",
    "backend": "local weights server (WSL2 transformers)",
    "description": "Lightweight low-latency inference engine for everyday conversation.",
    "quantization": "merged fp16",
    "approx_size_gb": 7.5,
}


# --------------------------------------------------------------------------- router

class IntelligenceRouter:
    """Single managed intelligence orchestration instance.

    Selects between HIGH (27B teacher) and QUICK (2B student) inference
    engines. Both engines receive the same shared identity, personality,
    and conversation context contract.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._mode: IntelligenceMode = IntelligenceMode.HIGH
        self._teacher_service: Optional[TeacherService] = None
        self._teacher_service_ready: bool = False
        self._inference_count = 0
        self._inference_lock = threading.Lock()

    # ------------------------------------------------------------------ mode

    def get_mode(self) -> IntelligenceMode:
        with self._lock:
            return self._mode

    def set_mode(self, mode: IntelligenceMode) -> dict[str, Any]:
        with self._lock:
            self._mode = mode
            return {
                "mode": mode.value,
                "active_model": MODEL_HIGH if mode == IntelligenceMode.HIGH else MODEL_QUICK,
                "message": f"Intelligence mode set to {mode.value}.",
            }

    # ------------------------------------------------------------------ availability

    def model_availability(self) -> dict[str, Any]:
        """Return availability for both models without loading either."""
        teacher_status: dict[str, Any] = {
            "available": False,
            "loaded": False,
            "error": None,
        }
        if _ti._LLAMA_CPP_AVAILABLE:
            # Check model file without instantiating the service.
            cfg = _ti.TeacherConfig()
            teacher_status["available"] = Path(cfg.model_path).is_file()
            if not teacher_status["available"]:
                teacher_status["error"] = f"model file not found: {cfg.model_path}"
        else:
            teacher_status["error"] = "llama-cpp-python backend not installed"

        quick_available = False
        quick_error: Optional[str] = None
        try:
            import urllib.request  # noqa: PLC0415
            import json as _json  # noqa: PLC0415
            req = urllib.request.Request(
                "http://127.0.0.1:8788/api/weights/status",
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=3) as resp:  # noqa: S110
                body = _json.loads(resp.read().decode("utf-8"))
            quick_available = body.get("status") == "ready"
        except Exception as exc:  # noqa: BLE001
            quick_error = str(exc)

        return {
            "HIGH": {
                **MODEL_HIGH,
                **teacher_status,
            },
            "QUICK": {
                **MODEL_QUICK,
                "available": quick_available,
                "loaded": quick_available,
                "error": quick_error,
            },
        }

    def status(self) -> dict[str, Any]:
        """Full router status including current mode and model availability."""
        with self._lock:
            mode = self._mode
            inference_in_progress = self._inference_count > 0
        return {
            "mode": mode.value,
            "active_model": MODEL_HIGH if mode == IntelligenceMode.HIGH else MODEL_QUICK,
            "models": self.model_availability(),
            "inference_in_progress": inference_in_progress,
        }

    # ------------------------------------------------------------------ teacher service (lazy)

    def _teacher(self) -> TeacherService:
        if self._teacher_service is None:
            self._teacher_service = TeacherService()
            self._teacher_service_ready = True
        return self._teacher_service

    # ------------------------------------------------------------------ generate

    def generate(
        self,
        prompt: str,
        *,
        mode: Optional[IntelligenceMode] = None,
        system: Optional[str] = None,
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        top_k: Optional[int] = None,
        max_tokens: Optional[int] = None,
        stop: Optional[list[str]] = None,
        context_packet: Optional[str] = None,
    ) -> dict[str, Any]:
        """Generate a completion through the selected inference engine.

        Returns a dict with keys:
          - text: str
          - success: bool
          - error: str | None
          - mode: str
          - model: dict
          - usage: dict
        """
        selected_mode = mode if mode is not None else self.get_mode()

        with self._inference_lock:
            self._inference_count += 1
        try:
            if selected_mode == IntelligenceMode.HIGH:
                return self._generate_high(
                    prompt,
                    system=system,
                    temperature=temperature,
                    top_p=top_p,
                    top_k=top_k,
                    max_tokens=max_tokens,
                    stop=stop,
                    context_packet=context_packet,
                )
            return self._generate_quick(
                prompt,
                system=system,
                temperature=temperature,
                top_p=top_p,
                top_k=top_k,
                max_tokens=max_tokens,
                stop=stop,
                context_packet=context_packet,
            )
        finally:
            with self._inference_lock:
                self._inference_count -= 1

    def _generate_high(
        self,
        prompt: str,
        *,
        system: Optional[str],
        temperature: Optional[float],
        top_p: Optional[float],
        top_k: Optional[int],
        max_tokens: Optional[int],
        stop: Optional[list[str]],
        context_packet: Optional[str],
    ) -> dict[str, Any]:
        """Route to the 27B teacher model via llama-cpp-python."""
        profile = HIGH_PROFILE
        service = self._teacher()

        # Build the full system prompt: ZenolithAI identity + personality.
        system_parts = [system or MODEL_FIRST_SYSTEM]
        system_parts.append(personality_system_suffix(load_personality()))
        if context_packet:
            system_parts.append(f"\n\nContext packet:\n{context_packet}")
        full_system = "\n".join(system_parts)

        # Combine system + prompt into a single prompt for llama-cpp.
        full_prompt = f"{full_system}\n\nUser: {prompt}\nAssistant:"

        result = service.generate(
            full_prompt,
            temperature=(
                temperature if temperature is not None else profile.temperature
            ),
            top_p=top_p if top_p is not None else profile.top_p,
            top_k=top_k if top_k is not None else profile.top_k,
            max_tokens=max_tokens if max_tokens is not None else profile.max_tokens,
            stop=stop or ["<|", "｟", "｠", "User:", "System:"],
        )

        return {
            "text": result.get("text", ""),
            "success": result.get("success", False),
            "error": result.get("error"),
            "mode": IntelligenceMode.HIGH.value,
            "model": MODEL_HIGH,
            "usage": result.get("usage", {}),
            "profile": {
                "ctx_len": profile.ctx_len,
                "temperature": profile.temperature,
                "top_p": profile.top_p,
                "top_k": profile.top_k,
                "max_tokens": profile.max_tokens,
            },
        }

    def _generate_quick(
        self,
        prompt: str,
        *,
        system: Optional[str],
        temperature: Optional[float],
        top_p: Optional[float],
        top_k: Optional[int],
        max_tokens: Optional[int],
        stop: Optional[list[str]],
        context_packet: Optional[str],
    ) -> dict[str, Any]:
        """Route to the 2B student model via local weights server (port 8788)."""
        profile = QUICK_PROFILE
        full_system = system or MODEL_FIRST_SYSTEM
        system_parts = [full_system]
        system_parts.append(personality_system_suffix(load_personality()))
        if context_packet:
            system_parts.append(f"\n\nContext packet:\n{context_packet}")
        full_system = "\n".join(system_parts)

        local = try_local_weights(
            full_system,
            _model_user_prompt(prompt, context_packet or ""),
        )
        if local is None:
            return {
                "text": "",
                "success": False,
                "error": "local weights server (2B) unreachable on port 8788",
                "mode": IntelligenceMode.QUICK.value,
                "model": MODEL_QUICK,
                "usage": {},
                "profile": {
                    "ctx_len": profile.ctx_len,
                    "temperature": profile.temperature,
                    "top_p": profile.top_p,
                    "top_k": profile.top_k,
                    "max_tokens": profile.max_tokens,
                },
            }

        return {
            "text": local,
            "success": True,
            "error": None,
            "mode": IntelligenceMode.QUICK.value,
            "model": MODEL_QUICK,
            "usage": {},
            "profile": {
                "ctx_len": profile.ctx_len,
                "temperature": profile.temperature,
                "top_p": profile.top_p,
                "top_k": profile.top_k,
                "max_tokens": profile.max_tokens,
            },
        }

    # ------------------------------------------------------------------ lifecycle

    def unload_teacher(self) -> dict[str, Any]:
        """Unload the 27B teacher model to free memory."""
        if self._teacher_service is None:
            return {"success": True, "loaded": False, "error": None, "message": "teacher not loaded"}
        return self._teacher_service.unload()


# --------------------------------------------------------------------------- singleton

_router_instance: Optional[IntelligenceRouter] = None
_router_lock = threading.Lock()


def get_intelligence_router() -> IntelligenceRouter:
    """Return the module-level intelligence router singleton."""
    global _router_instance
    with _router_lock:
        if _router_instance is None:
            _router_instance = IntelligenceRouter()
        return _router_instance
