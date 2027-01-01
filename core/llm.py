import os
import json

from langfuse.openai import AsyncOpenAI
from pydantic import ValidationError
from core.structure import ReAct
from utils.logging_setup import configure_logging

from typing import List
from openai.types.chat import ChatCompletion

logger = configure_logging("LLM")
MODEL_MAP = {
    "deepseek-flash": "https://api.deepseek.com",
    "deepseek-v4-pro": "https://api.deepseek.com",
    "kimi-k3": "https://api.moonshot.cn/v1",
}


class InitModelError(Exception): ...


class LLM:
    def __init__(self, model: str):
        if model not in MODEL_MAP:
            raise InitModelError(f"Model {model} is not supported. Supported models: {list(MODEL_MAP.keys())}")

        self.model = model
        api_key = os.environ.get(f"{model.split('-', 1)[0].upper()}_API_KEY")
        if not api_key:
            raise InitModelError(f"API key for model {self.model} is not set.")

        self.client = AsyncOpenAI(api_key=api_key, base_url=MODEL_MAP[self.model])

    async def response_context(self, messages: List[dict], tools: List[dict] | None = None):
        kwargs = dict(
            model=self.model,
            messages=messages,
            stream=False,
            response_format={'type': 'json_object'},
            # reasoning_effort="high",
            # extra_body={"thinking": {"type": "enabled"}},
        )

        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        response: ChatCompletion = await self.client.chat.completions.create(**kwargs)
        return response.choices[0].message

    # def parse_response(self, response: str) -> ReAct:
    #     try:
    #         response = ReAct.model_validate_json(response)
    #     except (json.JSONDecodeError, ValidationError) as e:
    #         response = ReAct(thought=str(e), action=None, results=None, error=response)

    #     logger.debug(f"[Walnut]Parsed response: {response}")
    #     return response
