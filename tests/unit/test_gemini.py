from __future__ import annotations

import pytest
from google.genai import types
from google.genai.models import AsyncModels
from pydantic import SecretStr

from tomato.adapters.ai_model import GeminiAdapter
from tomato.config import Settings
from tomato.shared.types import Row


def test_missing_key_does_not_enable_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = Settings(_env_file=None)
    assert settings.gemini_api_key is None
    with pytest.raises(ValueError, match="Gemini API key required"):
        GeminiAdapter(settings)


@pytest.mark.anyio
async def test_gemini_tool_and_text_translation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the LangChain adapter with an offline Gemini transport."""
    key = SecretStr("local-transport-test")
    settings = Settings(_env_file=None, gemini_api_key=key)
    assert key.get_secret_value() not in repr(settings)
    model = GeminiAdapter(settings)
    requests: list[Row] = []
    options = ["The restaurant is preparing the order.", "Your food is being prepared."]

    async def generate(self: AsyncModels, **payload: object) -> types.GenerateContentResponse:
        requests.append(payload)
        parts = (
            [
                types.Part.from_function_call(name="get_order_snapshot", args={}),
                types.Part.from_function_call(name="get_delay_assessment", args={}),
                types.Part.from_function_call(name="delete_order", args={}),
                types.Part.from_function_call(name="get_order_snapshot", args={"order_id": 42}),
            ]
            if len(requests) == 1
            else [types.Part.from_text(text="2" if len(requests) == 2 else "Delivered")]
        )
        return types.GenerateContentResponse(
            candidates=[
                types.Candidate(
                    content=types.Content(role="model", parts=parts),
                    finish_reason=types.FinishReason.STOP,
                )
            ]
        )

    monkeypatch.setattr(AsyncModels, "generate_content", generate)
    try:
        assert await model.request_tools("Why is my order late?") == [
            "get_order_snapshot",
            "get_delay_assessment",
        ]
        assert await model.explain(options) == options[1]
        with pytest.raises(ValueError, match="Invalid reply selection"):
            await model.explain(options)
    finally:
        await model.aclose()
    assert len(requests) == 3
    assert all(r["model"].removeprefix("models/") == "gemini-3.1-flash-lite" for r in requests)
    assert all(r["config"].http_options.timeout == 10_000 for r in requests)
    tools = requests[0]["config"].tools
    assert {f.name for t in tools for f in t.function_declarations} == {
        "get_order_snapshot",
        "get_delay_assessment",
    }
    assert not requests[1]["config"].tools
