"""Characterization and upgrade tests for AIRA Agent Gemini model configuration."""

from __future__ import annotations

import importlib
import sys

import pytest


def _clear_agent_model_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "ENABLE_GEMINI_4_UPGRADE",
        "MODEL_VERSION",
        "VERTEX_LOCATION",
        "THINKING_LEVEL",
        "GCP_PROJECT_ID",
        "GOOGLE_CLOUD_PROJECT",
        "_PROJECT_ID",
        "GCP_CREDENTIALS_PATH",
        "_GCP_STORAGE_CREDENTIALS",
        "GOOGLE_GENAI_USE_VERTEXAI",
        "GOOGLE_CLOUD_LOCATION",
        "GEMINI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)


def test_characterization_agent_current_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pin current Agent model defaults before enabling Gemini 4 upgrade."""
    import dotenv

    _clear_agent_model_env(monkeypatch)
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **kw: False)

    if "agent" in sys.modules:
        reloaded = importlib.reload(sys.modules["agent"])
    else:
        reloaded = importlib.import_module("agent")

    assert reloaded.root_agent.model == "gemini-3.5-flash"
    assert reloaded.root_agent.planner is None
    assert reloaded.root_agent.generate_content_config is not None
    assert reloaded.root_agent.generate_content_config.max_output_tokens == 8192
    assert reloaded.root_agent.generate_content_config.temperature == 0.1
