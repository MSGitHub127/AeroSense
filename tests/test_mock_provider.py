"""Unit tests for offline deterministic MockProvider domain synonym matching."""
from __future__ import annotations

from app.llm.mock_provider import MockProvider


def test_mock_provider_keyword_matching():
    """Verify that specific queries trigger relevant peer-reviewed guidance."""
    provider = MockProvider()

    # Query 1: Masks
    res_mask = provider.generate_air_consultation("What type of mask should we buy?", "context")
    assert "N95" in res_mask or "KF94" in res_mask

    # Query 2: Purifier
    res_purifier = provider.generate_air_consultation("How does an air purifier work?", "context")
    assert "HEPA" in res_purifier or "Corsi-Rosenthal" in res_purifier

    # Query 3: Jogging
    res_jog = provider.generate_air_consultation("Can I go for a morning jog at 6 AM?", "context")
    assert "inversion" in res_jog.lower() or "jogging" in res_jog.lower()

    # Query 4: Children
    res_child = provider.generate_air_consultation("Is it safe for young children to play outside?", "context")
    assert "children" in res_child.lower() or "infants" in res_child.lower()

    # Query 5: Cooking
    res_cook = provider.generate_air_consultation("Does cooking cause pollution indoors?", "context")
    assert "burner" in res_cook.lower() or "induction" in res_cook.lower()


def test_mock_provider_image_analysis() -> None:
    """Verify deterministic image report."""
    provider = MockProvider()
    report = provider.analyze_smog_image(b"fake_bytes_123", "image/jpeg", "Check smog")
    assert "Moderate-to-Heavy Atmospheric Haze" in report
    assert "PM2.5" in report


def test_gemini_provider_with_stubbed_client(monkeypatch) -> None:
    """Verify GeminiProvider call flow and upstream error sanitization without network access."""
    from types import SimpleNamespace

    import pytest

    from app.exceptions import RecommendationGenerationError
    from app.llm.gemini_provider import GeminiProvider

    class _FakeModels:
        def generate_content(self, **kwargs):
            return SimpleNamespace(text="Wear an N95 outdoors and keep bedrooms filtered.")

    class _FakeClient:
        def __init__(self, api_key: str) -> None:
            self.api_key = api_key
            self.models = _FakeModels()

    import google.genai as real_genai

    monkeypatch.setattr(real_genai, "Client", _FakeClient)
    provider = GeminiProvider(api_key="test-key", model="gemini-2.5-flash")

    answer = provider.generate_air_consultation("What mask?", "Delhi family")
    assert "N95" in answer

    vision_report = provider.analyze_smog_image(b"\x89PNG\r\n\x1a\n", "image/png", "Inspect haze")
    assert "N95" in vision_report

    # Upstream SDK failure must not leak raw internal error text
    def _boom(**kwargs):
        raise RuntimeError("INTERNAL_API_SECRET_TOKEN_LEAK")

    monkeypatch.setattr(provider.client.models, "generate_content", _boom)
    with pytest.raises(RecommendationGenerationError) as exc_info:
        provider.generate_air_consultation("Q?", "ctx")
    assert "INTERNAL_API_SECRET_TOKEN_LEAK" not in exc_info.value.message
