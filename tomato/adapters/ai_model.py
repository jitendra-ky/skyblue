from tomato.config import Settings


class BedrockAdapter:
    """Only the canonical intent and server-approved wording leave this process."""

    def __init__(self, settings: Settings) -> None:
        import os

        from botocore.config import Config
        from botocore.session import Session

        if not settings.aws_bearer_token_bedrock:
            raise ValueError("Bedrock token required")
        os.environ["AWS_BEARER_TOKEN_BEDROCK"] = (
            settings.aws_bearer_token_bedrock.get_secret_value()
        )
        # Keep the explicit bearer credential independent of interactive AWS profiles.
        session = Session()
        session.set_config_variable("config_file", os.devnull)
        session.set_config_variable("credentials_file", os.devnull)
        config = Config(
            region_name=settings.aws_region,
            connect_timeout=2,
            read_timeout=3,
            retries={"total_max_attempts": 1},
        )
        runtime = session.create_client("bedrock-runtime", config=config)
        control = session.create_client("bedrock", config=config)
        from langchain_aws import ChatBedrockConverse

        self.chat = ChatBedrockConverse(
            model_id=settings.support_model,
            region_name=settings.aws_region,
            bedrock_api_key=settings.aws_bearer_token_bedrock,
            temperature=0,
            max_tokens=160,
            client=runtime,
            bedrock_client=control,
            config=config,
        )
        self.tools = self.chat.bind_tools(
            [
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": description,
                        "parameters": {
                            "type": "object",
                            "properties": {},
                            "additionalProperties": False,
                        },
                    },
                }
                for name, description in (
                    ("get_order_snapshot", "Read current status of the bound order."),
                    ("get_delay_assessment", "Read delay evidence for the bound order."),
                )
            ]
        )

    async def request_tools(self, intent: str) -> list[str]:
        response = await self.tools.ainvoke(
            [
                (
                    "system",
                    "Request the snapshot tool for status. Request both tools for delay. The order is already bound.",
                ),
                ("human", intent),
            ]
        )
        return [c["name"] for c in response.tool_calls if not c["args"]]

    async def explain(self, options: list[str]) -> str:
        response = await self.chat.ainvoke(
            [
                ("system", "Repeat the clearest verified reply verbatim. Output only that reply."),
                ("human", "\n".join(options)),
            ]
        )
        return str(response.text).strip()
