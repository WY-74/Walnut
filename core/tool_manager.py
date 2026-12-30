from pathlib import Path
from typing import Any, Dict, List
from pydantic import BaseModel, ConfigDict, Field
from mcp.types import Tool
from mcp.client.stdio import stdio_client
from mcp import ClientSession, StdioServerParameters
from contextlib import AsyncExitStack, asynccontextmanager

from core.structure import SkillServerSpec, ToolSpec
from utils.logging_setup import configure_logging

logger = configure_logging("ToolManager")


class MCPConfig(BaseModel):
    name: str
    command: str
    args: list[str]
    env: dict[str, str]


class SKILLConfig(BaseModel):
    name: str
    path: str
    dependent_mcp_tools: list[str] = Field(default_factory=list)


class MCP(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    session: str
    tool: Tool


class SKILL(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    path: str
    description: str
    body: str
    dependent_mcp_tools: list[ClientSession]


class ToolRegistrationError(Exception): ...


class ToolCallingError(Exception): ...


class ToolManager:
    def __init__(self):
        self.mcp_sessions: dict[str, ClientSession] = {}
        self.mcps: dict[str, MCP] = {}
        self.skills: dict[str, SKILL] = {}

    def _load_tools_config(self, settings: Dict[str, Any]) -> tuple[list[MCPConfig], list[SKILLConfig]]:
        # MCP
        mcps: list[MCPConfig] = []

        try:
            for name, cfg in settings.get("mcps", {}).items():
                mcps.append(
                    MCPConfig(
                        name=name,
                        command=cfg["command"],
                        args=cfg.get("args", []),
                        env=cfg.get("env", {}),
                    )
                )
        except KeyError as e:
            raise ToolRegistrationError(f"Missing command for MCP {name}") from e

        # SKILL
        skills: list[SKILLConfig] = []
        for name, cfg in settings.get("skills", {}).items():
            try:
                skills.append(
                    SKILLConfig(name=name, path=cfg["path"], dependent_mcp_tools=cfg.get("dependent_mcp_tools", []))
                )
            except KeyError as e:
                raise ToolRegistrationError(f"Missing skill dir for skill {name}") from e

        return mcps, skills

    def get_available_tools_definition(self) -> List[dict]:
        tools = []
        for name, tool in self.mcps.items():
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

        for name, tool in self.skills.items():
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": tool.description,
                    },
                }
            )
        return tools

    @asynccontextmanager
    async def lifespan(self, settings: Dict[str, Any]):
        mcps, skills = self._load_tools_config(settings)

        async with AsyncExitStack() as stack:
            for m in mcps:
                await self._mcp_register(m, stack)

            self._skill_register(skills)
            yield self

    async def call_tool(self, tool_name: str, args: dict[str, Any]) -> dict[str, Any] | None:
        is_mcp = tool_name in self.mcps
        is_skill = tool_name in self.skills

        if is_mcp and is_skill:
            raise ToolCallingError(f"Tool {tool_name} exists as both MCP and Skill")

        if is_mcp:
            return await self._call_mcp(tool_name, args)
        elif is_skill:
            return self._call_skill(tool_name)
        else:
            raise ToolCallingError(f"Tool {tool_name} not found")

    # MCPS
    async def _mcp_register(self, m: MCPConfig, stack: AsyncExitStack) -> None:
        session = await stack.enter_async_context(self._open_mcp_session(m.command, m.args, m.env))
        self.mcp_sessions[m.name] = session

        tools = await session.list_tools()
        for tool in tools.tools:
            self.mcps[f"{m.name}-{tool.name}"] = MCP(session=m.name, tool=tool)

    @asynccontextmanager
    async def _open_mcp_session(self, command: str, args: list[str], env: dict[str, str] | None = None):
        params = StdioServerParameters(
            command=command,
            args=args,
            env=env or {},
        )

        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session

    def _get_mcp_session(self, sessions: list):
        _sessions = []
        for session in sessions:
            if session not in self.mcp_sessions:
                raise ToolRegistrationError(f"dependent_mcp_tools '{session}' not found.")
            else:
                _sessions.append(self.mcp_sessions[session])

        return _sessions

    async def _call_mcp(self, name: str, args: dict[str, Any]) -> dict[str, Any] | None:
        tool: MCP = self.mcps.get(name)
        if tool is None:
            raise ToolCallingError(f"Tool {name} not found")

        tool_session: ClientSession = self.mcp_sessions[tool.session]
        result = await tool_session.call_tool(tool.tool.name, args)

        parts = []
        for item in result.content:
            if getattr(item, "type", None) == "text":
                parts.append(item.text)
            else:
                parts.append(str(item))

        return "".join(parts)

    # def _list_mcp_tools(self, mcp_server_name: str | None = None) -> list[ToolSpec]:
    #     tools = list(self.mcp_tools.values())
    #     if mcp_server_name is not None:
    #         tools = [tool for tool in tools if tool.server_name == mcp_server_name]

    #     return sorted(tools, key=lambda item: f"{item.server_name}.{item.tool_name}")

    # def _format_mcp_tool_result(self, result: Any) -> dict[str, Any]:
    #     content_parts = []
    #     for item in result.content:
    #         if getattr(item, "type", None) == "text":
    #             content_parts.append(item.text)
    #         else:
    #             content_parts.append(str(item))

    #     payload: dict[str, Any] = {"content": content_parts}
    #     structured = getattr(result, "structuredContent", None)
    #     if structured is not None:
    #         payload["structuredContent"] = structured
    #     payload["isError"] = getattr(result, "isError", False)

    #     return payload

    # SKILLS
    def _skill_register(self, skills: list[SKILLConfig]) -> None:
        self.skills.clear()
        for s in skills:
            description, body = self._read_skill_markdown(s.path)
            self.skills[s.name] = SKILL(
                path=s.path,
                description=description,
                body=body,
                dependent_mcp_tools=self._get_mcp_session(s.dependent_mcp_tools),
            )

    def _read_skill_markdown(self, skill_dir: str) -> tuple[str, str]:
        data = (Path(skill_dir) / "skill.md").read_text(encoding="utf-8")

        parts = data.split("---", 2)

        description = parts[1].split(":", 2)[-1].strip()
        body = parts[-1].strip()

        return description, body

    def _call_skill(self, name: str):
        tool: SKILL = self.skills.get(name)
        if tool is None:
            raise ToolCallingError(f"Tool {name} not found")

        return f"需按照以下内容完成: {tool.body}"

    # def list_skills(self) -> list[ToolSpec]:
    #     return [
    #         ToolSpec(server_name="skill", tool_name=skill.skill_name, tool_description=skill.skill_description)
    #         for skill in sorted(self.skills.values(), key=lambda item: item.skill_name)
    #     ]

    def get_skill(self, skill_name: str) -> SkillServerSpec | None:
        return self.skills.get(skill_name)

    def get_skill_detail(self, skill_name: str) -> str:
        skill = self.get_skill(skill_name)
        if skill is None:
            return None

        _, detail = self._read_skill_markdown(skill.skill_path)
        return detail

    # def list_mcp_tools_for_skill(self, skill_name: str) -> list[ToolSpec]:
    #     skill = self.skills.get(skill_name)
    #     if skill is None:
    #         return None

    #     matched_tools = []
    #     need_mcp_server: list[str] = skill.skill_need_tools
    #     for mcp_server_name in need_mcp_server:
    #         if mcp_server_name not in self.tool_sessions:
    #             return None
    #         matched_tools += self._list_mcp_tools(mcp_server_name)

    #     return matched_tools
