"""A small health report. It names the user and profile and does not include secrets."""

from __future__ import annotations

import os


def health_report() -> dict:
    user = os.environ.get("USERNAME", "")
    profile = os.environ.get("USERPROFILE", "")
    return {
        "user": user,
        "profile": profile,
        "service_account": user.lower() == "zenolithai",
        "secrets_included": False,
        "model_measured": False,
    }
