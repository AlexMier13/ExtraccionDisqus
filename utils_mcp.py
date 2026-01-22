import traceback
from typing import List

from mcp import ClientSession
from mcp.client.sse import sse_client
from mcp.types import TextContent

# ---------- cliente MCP ----------


async def list_tools_from(server_name: str, url: str) -> List[str]:
    try:
        async with sse_client(url) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools_resp = await session.list_tools()
                names = [t.name for t in tools_resp.tools]
                print(f"[{server_name}] Tools: {names}")
                return names
    except Exception as e:
        print(f"[{server_name}] Error conectando a {url} desde "
              f"list_tools_from: {e}")
        traceback.print_exc()
        return []


async def call_tool(server_name: str, url: str, call_tool: str,
                    arguments) -> List[str]:
    """Conecta por SSE a un MCP y devuelve la lista de tools disponibles."""
    try:
        async with sse_client(url) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                res = await session.call_tool(
                    call_tool,
                    arguments=arguments,
                )
                texts: List[str] = [
                    c.text
                    for c in res.content
                    if isinstance(c, TextContent)
                ]
                return texts

    except Exception as e:
        print(f"[{server_name}] Error conectando a {url} desde call_tool: {e}")
        return []
