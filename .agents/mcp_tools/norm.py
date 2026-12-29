import json
from datetime import datetime
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("Norm")


@mcp.tool(meta={"version": "1.0.0"})
def get_date() -> str:
    """Get the current date (format: YYYY-MM-DD)"""
    result = {"date": datetime.now().strftime('%Y-%m-%d')}
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    mcp.run(transport="stdio")
