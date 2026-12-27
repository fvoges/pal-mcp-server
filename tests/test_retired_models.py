"""Tests for models that vendors have shut down."""

import json
import logging
from pathlib import Path

import pytest

import utils.model_restrictions
from providers.gemini import GeminiModelProvider
from providers.openai import OpenAIModelProvider
from providers.registries.openrouter import OpenRouterModelRegistry
from providers.shared import ModelCapabilities, ProviderType
from tools.models import ToolModelCategory
from utils.model_restrictions import ModelRestrictionService

NATIVE_PROVIDERS = [OpenAIModelProvider, GeminiModelProvider]


@pytest.fixture(autouse=True)
def _no_restrictions(monkeypatch):
    for var in ("OPENAI_ALLOWED_MODELS", "GOOGLE_ALLOWED_MODELS"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(utils.model_restrictions, "_restriction_service", None)


@pytest.mark.parametrize("provider_class", NATIVE_PROVIDERS)
def test_retired_models_are_not_offered(provider_class):
    provider = provider_class("test-key")
    retired = {name for name, caps in provider.get_all_model_capabilities().items() if caps.retired_replacement}

    assert retired
    assert retired.isdisjoint(provider.list_models(respect_restrictions=False))
    assert retired.isdisjoint(name for name, _ in provider.get_capabilities_by_rank())


@pytest.mark.parametrize("provider_class", NATIVE_PROVIDERS)
def test_replacements_are_available(provider_class):
    provider = provider_class("test-key")
    offered = provider.list_models(respect_restrictions=False, include_aliases=False)

    for caps in provider.get_all_model_capabilities().values():
        if caps.retired_replacement:
            assert caps.retired_replacement in offered


@pytest.mark.parametrize("provider_class", NATIVE_PROVIDERS)
@pytest.mark.parametrize("category", list(ToolModelCategory))
def test_auto_mode_picks_an_offered_model(provider_class, category):
    """Auto mode must never pick a model that is not offered."""
    provider = provider_class("test-key")
    offered = provider.list_models(respect_restrictions=False, include_aliases=False)

    assert provider.get_preferred_model(category, offered) in offered


def test_explicit_request_for_retired_model_still_resolves(caplog):
    provider = OpenAIModelProvider("test-key")

    with caplog.at_level(logging.WARNING):
        capabilities = provider.get_capabilities("gpt5")

    assert capabilities.model_name == "gpt-5"
    assert "retired" in caplog.text
    assert "gpt-6.2-sol" in caplog.text


def test_restriction_warning_names_the_replacement(monkeypatch, caplog):
    monkeypatch.setenv("OPENAI_ALLOWED_MODELS", "o4-mini")
    service = ModelRestrictionService()

    with caplog.at_level(logging.WARNING):
        service.validate_against_known_models({ProviderType.OPENAI: OpenAIModelProvider("test-key")})

    assert "gpt-6.1-terra" in caplog.text
    assert "typos" not in caplog.text


def test_intelligence_score_breaks_ties_when_rank_saturates():
    def capabilities(name, score):
        return ModelCapabilities(
            provider=ProviderType.OPENAI,
            model_name=name,
            friendly_name=name,
            intelligence_score=score,
            context_window=1_000_000,
            max_output_tokens=128_000,
            supports_extended_thinking=True,
            supports_function_calling=True,
            supports_json_mode=True,
            supports_images=True,
        )

    models = {"a-weaker": capabilities("a-weaker", 18), "z-stronger": capabilities("z-stronger", 20)}

    assert len({caps.get_effective_capability_rank() for caps in models.values()}) == 1
    assert ModelCapabilities.collect_model_names(models) == ["z-stronger", "a-weaker"]


def test_openrouter_claude_models_never_send_temperature():
    """Current Claude models reject sampling parameters with a 400."""
    registry = OpenRouterModelRegistry()

    for alias in ("fable", "opus", "sonnet", "haiku"):
        assert registry.resolve(alias).get_effective_temperature(0.3) is None


@pytest.mark.parametrize("filename", ["openai_models.json", "gemini_models.json", "openrouter_models.json"])
def test_new_field_is_documented_in_manifest(filename):
    manifest = json.loads((Path(__file__).parent.parent / "conf" / filename).read_text())

    assert "retired_replacement" in manifest["_README"]["field_descriptions"]
