from typing import Callable, Dict, Any

from core.llm import LLM
from core.messages import Messages
from core.tool_manager import ToolManager
from core.runtime import RunTime
from utils.sqlite_store import SQLiteStore
from utils.logging_setup import configure_logging

logger = configure_logging("BaseAgent")


class BaseAgent:
    description: str = ""

    def __init__(self, llm: LLM, progress_store: SQLiteStore | None = None, **available_agents):
        self.llm = llm
        self.progress_store = progress_store
        self.busy: bool = False
        self.node_name: str

        self._init_available_agents(available_agents)

    def _init_available_agents(self, available_agents: Dict[str, Callable]):
        for key, value in available_agents.items():
            setattr(self, key, value)

    async def run(
        self, query: str, runner: RunTime, messages: Messages, tool_manager: ToolManager, task_id: str, *args, **kwargs
    ):
        raise NotImplementedError("Subclasses must implement the run method.")

    async def run_without_runtime(self, query: str, extra: Any, *args, **kwargs):
        """
        Run the agent without a runtime.
        Suitable for single-turn Q&A tasks, avoiding the consumption associated with lengthy prompts.
        The output maintains a structure consistent with the Agent's `parse_result`.
        """
        messages = Messages()
        query = f"{query}结果以json格式返回\n补充信息:\n{str(extra)}"
        # When response_format is set to json_object, the prompt must contain the word "json" (in any form)

        messages.add_message("user", query)
        result: str = await self.llm.response_context(messages.context, with_react=False)
        return self.parse_result(result)

    def init_messages(self, messages: Messages, tool_manager: ToolManager, *args, **kwargs) -> Messages:
        raise NotImplementedError("Subclasses must implement the init_messages method.")

    def handle_action(self, *args, **kwargs) -> Callable:
        async def handler(action):
            raise NotImplementedError("Subclasses must implement the handle_action method.")

        return handler

    def parse_result(self, *args, **kwargs) -> Callable:
        async def handler(result):
            raise NotImplementedError("Subclasses must implement the parse_result method.")

        return handler
