from __future__ import annotations

import pytest

from tomato.adapters.ai_model import BedrockAdapter
from tomato.config import Settings
from tomato.shared.types import Row


@pytest.mark.anyio
async def test_langchain_bedrock_tool_and_text_translation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise real LangChain serialization with an offline Bedrock transport."""
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "local-transport-test")
    model = BedrockAdapter(Settings(_env_file=None))
    requests: list[Row] = []

    def converse(**payload: object) -> Row:
        requests.append(payload)
        tool_request = "toolConfig" in payload
        return {
            "output": {
                "message": {
                    "role": "assistant",
                    "content": [
                        {
                            "toolUse": {
                                "toolUseId": "snapshot",
                                "name": "get_order_snapshot",
                                "input": {},
                            }
                        }
                        if tool_request
                        else {"text": "The restaurant is preparing the order."}
                    ],
                }
            },
            "stopReason": "tool_use" if tool_request else "end_turn",
            "usage": {"inputTokens": 8, "outputTokens": 8, "totalTokens": 16},
            "metrics": {"latencyMs": 10},
            "ResponseMetadata": {"HTTPStatusCode": 200},
        }

    monkeypatch.setattr(model.chat.client, "converse", converse)
    assert await model.request_tools("Where is my order?") == ["get_order_snapshot"]
    sentence = "The restaurant is preparing the order."
    assert await model.explain([sentence]) == sentence
    assert len(requests) == 2
    assert {t["toolSpec"]["name"] for t in requests[0]["toolConfig"]["tools"]} == {
        "get_order_snapshot",
        "get_delay_assessment",
    }
    assert "toolConfig" not in requests[1]
