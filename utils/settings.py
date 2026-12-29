import os
import json
from pathlib import Path
from utils.logging_setup import configure_logging

logger = configure_logging("Settings")


class LoadSettingsError(Exception): ...


def _resolve_env_value(value: str) -> str:
    if value.startswith("${") and value.endswith("}"):
        return os.environ.get(value[2:-1], '')
    return value


def load_settings(path: str = "settings.json") -> dict[str, any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise LoadSettingsError(f"Invalid JSON in settings file: {path}") from e
    except OSError as e:
        raise LoadSettingsError(f"Unable to read settings file: {path}") from e

    # Resolve environment variables for MCP servers
    mcp_servers = data.get("mcps", {})
    for name, cfg in mcp_servers.items():
        _env = cfg.get("env", {})
        for key, value in _env.items():
            _env[key] = _resolve_env_value(str(value))
        mcp_servers[name]["env"] = _env

    return data
