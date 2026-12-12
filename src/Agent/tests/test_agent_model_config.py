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


def test_agent_upgrade_flag_on_uses_vertex_global_gemini4_and_builtin_planner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os

    import dotenv
    from google.adk.models.google_llm import Gemini
    from google.adk.planners import BuiltInPlanner
    from google.genai import types

    _clear_agent_model_env(monkeypatch)
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **kw: False)
    monkeypatch.setenv("ENABLE_GEMINI_4_UPGRADE", "true")
    monkeypatch.setenv("GCP_PROJECT_ID", "aira-prod")

    reloaded = importlib.reload(importlib.import_module("agent"))

    assert isinstance(reloaded.root_agent.model, Gemini)
    assert reloaded.root_agent.model.model == "gemini-4-hydrogen"
    assert reloaded.root_agent.model.client_kwargs == {
        "vertexai": True,
        "project": "aira-prod",
        "location": "global",
    }
    assert "GOOGLE_CLOUD_LOCATION" not in os.environ
    assert isinstance(reloaded.root_agent.planner, BuiltInPlanner)
    assert (
        reloaded.root_agent.planner.thinking_config.thinking_level
        == types.ThinkingLevel.MEDIUM
    )
    assert reloaded.root_agent.generate_content_config is not None
    assert reloaded.root_agent.generate_content_config.temperature is None
    assert reloaded.root_agent.generate_content_config.max_output_tokens == 8192


def test_agent_normalizes_whitespace_and_uppercase_and_rejects_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from google.adk.models.google_llm import Gemini
    from google.genai import types

    import agent

    _clear_agent_model_env(monkeypatch)
    monkeypatch.setenv("ENABLE_GEMINI_4_UPGRADE", "true")
    monkeypatch.setenv("GCP_PROJECT_ID", "aira-prod")
    monkeypatch.setenv("MODEL_VERSION", "   ")
    monkeypatch.setenv("VERTEX_LOCATION", "  GLOBAL ")
    monkeypatch.setenv("THINKING_LEVEL", "   ")

    model = agent._build_agent_model()
    planner = agent._build_agent_planner()
    assert isinstance(model, Gemini)
    assert model.model == "gemini-4-hydrogen"
    assert model.client_kwargs is not None
    assert model.client_kwargs["location"] == "global"
    assert planner is not None
    assert planner.thinking_config.thinking_level == types.ThinkingLevel.MEDIUM

    monkeypatch.setenv("VERTEX_LOCATION", "bad/location")
    with pytest.raises(ValueError):
        agent._build_agent_model()

    monkeypatch.setenv("VERTEX_LOCATION", "global")
    monkeypatch.setenv("THINKING_LEVEL", "MINIMAL")
    with pytest.raises(ValueError):
        agent._build_agent_planner()

    monkeypatch.setenv("THINKING_LEVEL", "MEDIUM")
    monkeypatch.setenv("MODEL_VERSION", "../bad-model")
    with pytest.raises(ValueError):
        agent._build_agent_model()

    monkeypatch.setenv("MODEL_VERSION", "gemini-4-hydrogen")
    monkeypatch.setenv("GCP_PROJECT_ID", "../bad-proj")
    with pytest.raises(ValueError):
        agent._build_agent_model()


def test_agent_local_credentials_path_and_missing_file_fallback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    from google.adk.models.google_llm import Gemini
    from google.oauth2 import service_account

    import agent

    _clear_agent_model_env(monkeypatch)
    monkeypatch.setenv("ENABLE_GEMINI_4_UPGRADE", "true")
    monkeypatch.setenv("GCP_PROJECT_ID", "aira-local")

    # Missing file or directory path falls back cleanly to ADC without crashing
    monkeypatch.setenv("GCP_CREDENTIALS_PATH", str(tmp_path / "does-not-exist.json"))
    model_missing = agent._build_agent_model()
    assert isinstance(model_missing, Gemini)
    assert model_missing.client_kwargs is not None
    assert "credentials" not in model_missing.client_kwargs

    monkeypatch.setenv("GCP_CREDENTIALS_PATH", str(tmp_path))
    model_dir = agent._build_agent_model()
    assert isinstance(model_dir, Gemini)
    assert model_dir.client_kwargs is not None
    assert "credentials" not in model_dir.client_kwargs

    # Existing file loads service_account.Credentials with cloud-platform scope
    fake_sa_file = tmp_path / "sa.json"
    fake_sa_file.write_text("{}", encoding="utf-8")
    loaded_calls: list[tuple[str, object]] = []
    sentinel_creds = object()

    def _fake_from_file(path: str, *, scopes=None):
        loaded_calls.append((path, scopes))
        return sentinel_creds

    monkeypatch.setattr(
        service_account.Credentials, "from_service_account_file", _fake_from_file
    )
    monkeypatch.setenv("GCP_CREDENTIALS_PATH", str(fake_sa_file))
    model_with_creds = agent._build_agent_model()
    assert isinstance(model_with_creds, Gemini)
    assert model_with_creds.client_kwargs is not None
    assert model_with_creds.client_kwargs["credentials"] is sentinel_creds
    assert loaded_calls == [
        (str(fake_sa_file), ["https://www.googleapis.com/auth/cloud-platform"])
    ]


def test_agent_local_dev_opt_out_and_no_project_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import agent

    _clear_agent_model_env(monkeypatch)
    monkeypatch.setenv("ENABLE_GEMINI_4_UPGRADE", "true")
    monkeypatch.setenv("GCP_PROJECT_ID", "aira-local")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")

    assert agent._build_agent_model() == "gemini-4-hydrogen"

    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    assert agent._build_agent_model() == "gemini-4-hydrogen"
