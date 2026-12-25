from tomato.config import Settings

TOOLS = {
    "get_order_snapshot": "Read the current status of the authorized order.",
    "get_delay_assessment": "Read delay evidence for the same order.",
}


class GeminiAdapter:
    """Only canonical intents and verified response choices go to Gemini."""

    def __init__(self, settings: Settings) -> None:
        if not settings.gemini_api_key:
            raise ValueError("Gemini API key required")

        from langchain_google_genai import ChatGoogleGenerativeAI

        self.chat = ChatGoogleGenerativeAI(
            model=settings.support_model,
            api_key=settings.gemini_api_key,
            vertexai=False,
            use_interactions_api=False,
            max_tokens=256,
            # Gemini requires a 10 s minimum deadline. The handler caps each await
            # separately so a slow response still falls back within its budget.
            request_timeout=10,
            retries=1,
        )
        self.tools = self.chat.bind_tools(
            [
                {
                    "name": name,
                    "description": description,
                    "parameters": {"type": "object", "properties": {}},
                }
                for name, description in TOOLS.items()
            ],
            tool_choice="any",
        )

    async def request_tools(self, intent: str) -> list[str]:
        response = await self.tools.ainvoke(
            [
                (
                    "system",
                    "Request the snapshot for status. For delays request both tools. "
                    "The order is already bound. Do not supply arguments.",
                ),
                ("human", intent),
            ]
        )
        return [
            call["name"]
            for call in response.tool_calls
            if call["name"] in TOOLS and not call["args"]
        ]

    async def explain(self, options: list[str]) -> str:
        response = await self.chat.ainvoke(
            [
                ("system", "Repeat the clearest verified reply verbatim. Output only that reply."),
                ("human", "\n".join(options)),
            ]
        )
        return str(response.text).strip()

    async def aclose(self) -> None:
        await self.chat.aclose()
