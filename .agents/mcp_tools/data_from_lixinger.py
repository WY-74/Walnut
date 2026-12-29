import os
import json
import requests
from mcp.server.fastmcp import FastMCP

from typing import Annotated

mcp = FastMCP("DataFromLixinger")


@mcp.tool(meta={"version": "1.0.0"})
def fundamental(stockcode: str, date: str) -> str:
    """Get the PE-TTM of a stockcode on a specific day"""
    response = requests.post(
        url="https://open.lixinger.com/api/hk/index/fundamental",
        json={
            "token": os.environ.get('LIXINGER_TOKEN'),
            "date": date,
            "stockCodes": [stockcode],
            "metricsList": [
                "pe_ttm.y5.mcw.cvpos",
            ],
        },
    )

    return json.dumps(response.json(), ensure_ascii=False, separators=(",", ":"))


@mcp.tool(meta={"version": "1.0.0"})
def get_hk_stockcode(name: Annotated[str, "Stock name"]) -> str:
    """Get the stockcode for a Hong Kong-listed stock."""
    response = requests.post(
        url="https://open.lixinger.com/api/hk/index",
        json={"token": os.environ.get('LIXINGER_TOKEN')},
    )

    data = response.json()
    for item in data.get("data", []):
        if item.get("name") != name:
            continue
        else:
            return json.dumps({"stockCode": item.get("stockCode")}, ensure_ascii=False, separators=(",", ":"))

    return json.dumps({"stockCode": None}, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    mcp.run(transport="stdio")
