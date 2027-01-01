import json
from core.llm import LLM
from core.runtime import RunTime
from core.messages import Messages

from typing import Callable
from core.tool_manager import SKILL
from openai.types.chat import ChatCompletionMessageFunctionToolCall


class SkillExecutorError(Exception): ...


class SkillExecutor:
    def __init__(self, llm: LLM, runner: RunTime):
        self.llm = llm
        self.runner = runner

    async def execute(self, query: str, skill: SKILL):
        messages = Messages()

        messages.add_message("system", f"{skill.body}\n以Json格式返回结果")
        messages.add_message("user", query)

        return await self.runner.run(
            self.llm,
            messages,
            available_tools=self.get_available_tools_definition(skill),
            result_handler=self._handle_result(),
            action_handler=self._handle_action(skill),
        )

    def get_available_tools_definition(self, skill: SKILL):
        tools = []
        for name, tool in skill.dependent_mcp_tools.items():
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": tool.tool.description,
                        "parameters": tool.tool.inputSchema,
                    },
                }
            )
        return tools

    def _handle_result(self) -> Callable:
        async def handler(result):
            return result

        return handler

    def _handle_action(self, skill: SKILL) -> Callable:
        async def handler(tc: ChatCompletionMessageFunctionToolCall):
            args = json.loads(tc.function.arguments or "{}")
            try:
                _session = skill.dependent_mcp_tools[tc.function.name].session
                _tool = skill.dependent_mcp_tools[tc.function.name].tool

                result = await _session.call_tool(_tool.name, args)
                _parts = []
                for item in result.content:
                    if getattr(item, "type", None) == "text":
                        _parts.append(item.text)
                    else:
                        _parts.append(str(item))

                return "".join(_parts)
            except Exception as e:
                raise SkillExecutorError(f"Error calling {tc.function.name}: {e}") from e

        return handler
