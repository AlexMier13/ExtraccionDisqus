# disqus/main.py
from __future__ import annotations

from typing import Any, Dict, Optional

from mcp.server.fastmcp import FastMCP

# Ajusta este import si disqusAPI está en otro paquete/ruta
from .API_disqus.call_disqus import (get_news_and_comments_between_timestamps,
                                     parse_timestamp)

# mcp = FastMCP("Disqus-MCP", host="127.0.0.1", port=8007)
mcp = FastMCP("Disqus-MCP", host="0.0.0.0", port=8007)


@mcp.tool()
def ListNewsWithComments(
    since: str,
    until: str,
    forum: str,
    max_threads: Optional[int] = None,
    max_comments: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Devuelve noticias (threads) y sus comentarios entre dos timestamps.

    - since / until: pueden ser Unix timestamp (segundos) o fecha/hora ISO
      (YYYY-MM-DD o YYYY-MM-DDTHH:MM:SS).
    - forum: shortname del foro de Disqus (ej: "el-pais-1").
    - max_threads: máximo número de noticias/hilos a extraer (None=sin límite).
    - max_comments: máximo número de comentarios por hilo (None = sin límite).

    Estructura de retorno:
    {
      "status": { "ok": bool, "rate_limited": bool, "status_code": int | None},
      "results": [
        {
          "noticia": { ... },
          "comentarios": [ { ... }, ... ]
        },
        ...
      ],
      "count": int  # número de noticias devueltas
    }
    """
    # Parsear timestamps (acepta Unix o ISO)
    since_ts = parse_timestamp(since)
    until_ts = parse_timestamp(until)

    try:
        results, status = get_news_and_comments_between_timestamps(
            since_ts=since_ts,
            until_ts=until_ts,
            forum=forum,
            max_threads=max_threads,
            max_comments=max_comments,
        )
    except Exception as e:
        # Fallback defensivo: el cliente SIEMPRE recibe un JSON con status
        status = {
            "ok": False,
            "rate_limited": False,
            "status_code": None,
            "forum": forum,
            "error": str(e),
        }
        results = []

    return {
        "status": status,
        "results": results,
        "count": len(results),
    }


if __name__ == "__main__":
    mcp.run(transport="sse")
