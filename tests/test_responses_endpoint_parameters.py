"""Tests for request parameters sent to the OpenAI responses endpoint and Gemini client."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from providers.gemini import GeminiModelProvider
from providers.openai import OpenAIModelProvider

IMAGE_PATH = str(Path(__file__).parent / "triangle.png")


@pytest.fixture
def responses_create(monkeypatch):
    monkeypatch.delenv("OPENAI_ALLOWED_MODELS", raising=False)
    monkeypatch.setattr("utils.model_restrictions._restriction_service", None)
    with patch("providers.openai_compatible.OpenAI") as openai_class:
        create = openai_class.return_value.responses.create
        create.return_value = MagicMock(output_text="ok", model="gpt-6.2-sol", id="x", created_at=0, usage=None)
        yield create


def test_images_use_responses_content_parts(responses_create):
    OpenAIModelProvider("test-key").generate_content("What shape?", model_name="gpt-6.2-sol", images=[IMAGE_PATH])

    text_part, image_part = responses_create.call_args.kwargs["input"][0]["content"]
    assert text_part == {"type": "input_text", "text": "What shape?"}
    assert image_part["type"] == "input_image"
    assert image_part["image_url"].startswith("data:image/png;base64,")


def test_output_limit_uses_responses_parameter_name(responses_create):
    OpenAIModelProvider("test-key").generate_content("Hi", model_name="gpt-6.2-sol", max_output_tokens=500)

    kwargs = responses_create.call_args.kwargs
    assert kwargs["max_output_tokens"] == 500
    assert "max_completion_tokens" not in kwargs


def test_image_data_is_not_logged():
    params = {
        "input": [{"role": "user", "content": [{"type": "input_image", "image_url": "data:image/png;base64,AAAA"}]}]
    }

    assert "AAAA" not in str(OpenAIModelProvider("test-key")._sanitize_for_logging(params))


@pytest.mark.parametrize("override,expected", [(None, "v1beta"), ("v1", None)])
def test_gemini_api_version_is_pinned_unless_overridden(monkeypatch, override, expected):
    monkeypatch.setattr(
        "providers.gemini.get_env", lambda key, *_: override if key == "GOOGLE_GENAI_API_VERSION" else None
    )
    with patch("providers.gemini.genai.Client") as client_class:
        _ = GeminiModelProvider("test-key").client

    http_options = client_class.call_args.kwargs.get("http_options")
    assert (http_options.api_version if http_options else None) == expected
