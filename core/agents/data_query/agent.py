import json
from langfuse import get_client

from typing import Callable
from openai.types.chat import ChatCompletionMessageFunctionToolCall

from .prompt import SYSTEM_PROMPT
from core.llm import LLM
from core.runtime import RunTime
from core.message import Messages
from core.tool_manager import ToolManager
from core.agents import BaseAgent
from utils.sqlite_store import SQLiteStore


class DataQueryAgentError(Exception): ...


class DataQueryAgent(BaseAgent):
    def __init__(self, llm: LLM, progress_store: SQLiteStore | None = None):
        super().__init__(llm=llm, progress_store=progress_store)

        self.node_name = "DataQuery"

    async def run(self, query: str, runner: RunTime, messages: Messages, tool_manager: ToolManager, task_id: str):
        """Run the DataQueryAgent."""
        self.progress_store.start_node(task_id=task_id, node=self.node_name)

        if not messages.context:
            self.init_message(messages=messages)
            messages.add_message("user", query)

        with get_client().start_as_current_observation(
            as_type="span",
            name="agent.data_query",
            input={"query": query},
        ) as span:
            result = await runner.run(
                self.llm,
                messages,
                tool_manager.get_available_tools_definition(),
                result_handler=self._handle_result(),
                action_handler=self._handle_action(tool_manager),
            )
            span.update(output=result)

        self.progress_store.finish_node(task_id=task_id, node=self.node_name, final_context=result, status_code=1)
        return result

    def init_message(self, messages: Messages) -> Messages:
        messages.add_message("system", SYSTEM_PROMPT)

    def _handle_action(self, tool_manager: ToolManager) -> Callable:
        async def handler(tc: ChatCompletionMessageFunctionToolCall):
            args = json.loads(tc.function.arguments or "{}")
            try:
                return await tool_manager.call_tool(tc.function.name, args)
            except Exception as e:
                raise DataQueryAgentError(f"Error calling tool {tc.function.name}: {e}") from e

        return handler

    def _handle_result(self) -> Callable:
        async def handler(result):
            try:
                json.loads(result)
            except json.JSONDecodeError as e:
                raise DataQueryAgentError("Error parsing result. Please re-check the format and return.") from e
            return result

        return handler
