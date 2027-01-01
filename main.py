# TODO: skill支持模板
# TODO: agent目录结构，Agent暴露为工具然后被Main调用，看coplite
# TODO：数据Pydantic验证与容错
# TODO：Langfuse session链路，metadata完善
# TODO：MCP工具错误结果的处理
# TODO: import顺序
# TODO：.agents 改为 .tools
# TODO: 如果之后 MCP 连接管理、重连、并发或错误处理变复杂，再提取一个 McpService，让它统一负责连接、发现、调用、关闭。比只提取一个 McpExecutor 更有明确边界。
# TODO: 函数参数明确化例如工具server，fullname等
# TODO: 特殊符号定义抽离为变量：例如skill的---，fullname的-
# TODO: 工具整理

import asyncio
from langfuse import get_client, propagate_attributes

from utils.settings import load_settings
from utils.logging_setup import configure_logging
from core.llm import LLM
from core.messages import Messages
from core.skill_executor import SkillExecutor
from core.tool_manager import ToolManager
from core.agents import DataQueryAgent
from core.runtime import RunTime
from utils.sqlite_store import SQLiteStore
from utils.tui import show_boot_screen, ask_query, show_bye, show_result, show_error

logger = configure_logging("Main")


class LangfuseError(Exception): ...


def _init_walnut(settings: dict):
    langfuse = get_client()
    if not langfuse.auth_check():
        raise LangfuseError(f"Langfuse authentication failed.")

    _model = settings.get("model", "deepseek-flash")
    _runtime_max_loops = settings.get("runtime_max_loops", 5)
    _db = settings.get("sqlite_path", "logs/progress.db")
    _version = settings.get("version", "")

    llm = LLM(_model)
    runner = RunTime(_runtime_max_loops)
    tool_manager = ToolManager(skill_executor=SkillExecutor(llm, runner).execute)
    messages = Messages()
    progress_store = SQLiteStore(_db)

    show_boot_screen(version=_version, model=_model)

    return (
        langfuse,
        llm,
        runner,
        tool_manager,
        messages,
        progress_store,
        {"mcps": settings.get("mcps", {}), "skills": settings.get("skills", {})},
    )


async def _start_server() -> None:
    settings = load_settings()
    langfuse, llm, runner, tool_manager, messages, progress_store, settings = _init_walnut(settings)

    # main_agent = MainAgent(
    #     llm=llm,
    #     progress_store=progress_store,
    #     data_query_agent=DataQueryAgent(llm=llm, progress_store=progress_store)
    # )
    data_query_agent = DataQueryAgent(llm=llm, progress_store=progress_store)

    session_id = progress_store.start_session()
    async with tool_manager.lifespan(settings):
        while True:
            try:
                query = ask_query()
                if not query:
                    continue
                if query.lower() == "exit":
                    show_bye()
                    break

                try:
                    task_id = progress_store.start_task(session_id, query)
                    with propagate_attributes(
                        session_id=session_id,
                        metadata={"task_id": task_id},
                        tags=["walnut", "cli"],
                    ):
                        with langfuse.start_as_current_observation(
                            as_type="span",
                            name="walnut",
                            input={"query": query},
                        ) as trace:
                            # result = await main_agent.run(
                            #     query, runner=runner, message=message, tool_manager=tool_manager, task_id=task_id
                            # )
                            result = await data_query_agent.run(
                                query, runner=runner, messages=messages, tool_manager=tool_manager, task_id=task_id
                            )
                            trace.update(output={"result": result})
                    progress_store.finish_task(task_id, 1)
                    show_result(result)
                except Exception as e:
                    progress_store.finish_task(task_id, 0)
                    show_error(e)
                finally:
                    # messages.clear_plan()
                    langfuse.flush()

            except (KeyboardInterrupt, EOFError):
                show_bye()
                break


def main():
    try:
        asyncio.run(_start_server())
        return 0
    except Exception as e:
        show_error(e)
        return 1


if __name__ == "__main__":
    SystemExit(main())
