from pydantic import BaseModel
from typing import Any, Awaitable, Callable

from core.llm import LLM
from core.message import Messages
from core.tool_manager import ToolManager
from utils.logging_setup import configure_logging

logger = configure_logging("RunTime")

ActionHandler = Callable[[str, str], Awaitable[Any]]
ResultHandler = Callable[[str, str], Awaitable[Any]]


class RunTimeError(Exception): ...


class RunTime:
    def __init__(self, max_loops: int = 5):
        self.max_loops = max_loops
        logger.info(f"[Walnut] RunTime initialized with max_loops: {self.max_loops}")

    async def run(
        self,
        llm: LLM,
        messages: Messages,
        tool_manager: ToolManager,
        *,
        result_handler: ResultHandler,
        action_handler: ActionHandler | None = None,
        caller: str = "WALNUT",
    ) -> BaseModel:
        logger.info(f"[Walnut-{caller}] Starting run with max_loops: {self.max_loops}")

        available_tools = tool_manager.get_available_tools_definition()

        for i in range(self.max_loops):
            response = await llm.response_context(messages.context, tools=available_tools)
            messages.add_assistant_message(response)

            logger.info(f"[Walnut-{caller}-loop{i + 1}] Received response from LLM")

            # Handle results from the LLM response
            if not response.tool_calls:
                try:
                    result = await result_handler(response.content)
                except Exception as e:
                    messages.add_message("user", str(e))
                    continue

                logger.info(f"[Walnut-{caller}-loop{i + 1}] Get result")
                return result

            # Handle action from the LLM response
            for tc in response.tool_calls:
                observation = await action_handler(tc)
                messages.add_observation_message(tc.id, tc.function.name, observation)

            logger.info(f"[Walnut-{caller}-loop{i + 1}] Get observation")

        logger.error(f"[Walnut-{caller}] Run terminated after reaching max loops: {self.max_loops}")
        raise RunTimeError("Exceeded max_loops")
