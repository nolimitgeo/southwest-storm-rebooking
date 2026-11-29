"""Model settings for asking a model (through OpenRouter) about a rebooking.

Read the same way repository.py reads the Supabase settings: from the
environment (loaded from .env), with a clear error when something is missing.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


@dataclass(frozen=True)
class ModelSettings:
    api_key: str
    model: str
    base_url: str = OPENROUTER_BASE_URL

    @classmethod
    def from_env(cls) -> "ModelSettings":
        api_key = os.environ.get("OPENROUTER_API_KEY")
        model = os.environ.get("OPENROUTER_MODEL")
        if not api_key:
            raise RuntimeError("Set OPENROUTER_API_KEY in service/.env (https://openrouter.ai/keys)")
        if not model:
            raise RuntimeError(
                "Set OPENROUTER_MODEL in service/.env to an OpenRouter model id (https://openrouter.ai/models)"
            )
        return cls(api_key=api_key, model=model)
