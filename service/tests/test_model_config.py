import pytest

from app.model_config import OPENROUTER_BASE_URL, ModelSettings


def test_reads_key_and_model(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "some/model")
    s = ModelSettings.from_env()
    assert (s.api_key, s.model, s.base_url) == ("test-key", "some/model", OPENROUTER_BASE_URL)


@pytest.mark.parametrize("missing", ["OPENROUTER_API_KEY", "OPENROUTER_MODEL"])
def test_clear_error_when_missing(monkeypatch, missing):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "some/model")
    monkeypatch.delenv(missing)
    with pytest.raises(RuntimeError, match=missing):
        ModelSettings.from_env()
