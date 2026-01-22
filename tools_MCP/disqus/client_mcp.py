# client_disqus.py
import asyncio
import json
from typing import Any, Callable, Optional

from mcp import ClientSession
from mcp.client.sse import sse_client

SSE_URL = "http://127.0.0.1:8007/sse"


def _print_json(value: Any) -> bool:
    """Print as pretty JSON. Return True if it worked, False otherwise."""
    try:
        print(json.dumps(value, ensure_ascii=False, indent=2))
        return True
    except Exception:
        return False


def _get_text(item: Any) -> Optional[str]:
    text = getattr(item, "text", None)
    return text if text is not None else None


def _get_json_attr_or_method(item: Any) -> Any:
    j = getattr(item, "json", None)
    if j is None:
        return None
    try:
        return j() if callable(j) else j
    except Exception:
        return None


def _get_data(item: Any) -> Any:
    return getattr(item, "data", None)


def _get_pydantic_dump(item: Any) -> Any:
    dump = getattr(item, "model_dump", None)
    if dump is None or not callable(dump):
        return None
    try:
        return dump()
    except Exception:
        return None


def show(item: Any) -> None:
    # 1) Texto simple
    text = _get_text(item)
    if text is not None:
        print(text)
        return

    # 2–4) Best-effort JSON-like views
    getters: list[Callable[[Any], Any]] = [
        _get_json_attr_or_method,
        _get_data,
        _get_pydantic_dump,
    ]

    for get_value in getters:
        value = get_value(item)
        if value is not None and _print_json(value):
            return

    # 5) Último recurso
    try:
        print(
            json.dumps(
                item,
                default=lambda o: o.__dict__,
                ensure_ascii=False,
                indent=2,
            )
        )
    except Exception:
        print(repr(item))


async def run():
    async with sse_client(SSE_URL) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = (await session.list_tools()).tools
            print("Tools disponibles:", [t.name for t in tools])

            # Llamada de prueba:
            # - since / until en ISO (pueden ser también timestamps Unix en
            #   segundos)
            # - max_threads=1 → solo una noticia
            # - max_comments=2 → dos comentarios por noticia como máximo
            res = await session.call_tool(
                "ListNewsWithComments",
                arguments={
                    "since": "2025-10-20",
                    "until": "2025-10-21",
                    "forum": "el-pais-1",
                    "max_threads": 1,
                    "max_comments": 2,
                },
            )

            for c in res.content:
                show(c)


if __name__ == "__main__":
    asyncio.run(run())
