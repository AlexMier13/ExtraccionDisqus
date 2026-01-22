# client_anonymizer.py
import asyncio
import json
from typing import Any

from mcp import ClientSession
from mcp.client.sse import sse_client  # transporte SSE

SSE_URL = "http://127.0.0.1:8009/sse"  # ruta expuesta por Anonymizer-MCP


def _print_content_item(item: Any) -> None:
    """
    Imprime de forma robusta los items de contenido devueltos por MCP,
    sean de tipo texto o JSON.
    """
    # mcp content suele ser algo como TextContent(JSONContent) con .text/.json
    if hasattr(item, "text") and item.text is not None:
        print(item.text)
        return
    if hasattr(item, "json") and item.json is not None:
        print(json.dumps(item.json, ensure_ascii=False, indent=2))
        return
    # fallback: imprime la representación cruda
    try:
        print(json.dumps(item, default=lambda o: o.__dict__,
              ensure_ascii=False, indent=2))
    except Exception:
        print(repr(item))


async def run():
    # 1) Abrimos la conexión SSE y creamos la sesión MCP
    async with sse_client(SSE_URL) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # 4) Probar Anonymize con JSON
            print("\n== Llamada: AnonymizeJSON ==")
            payload = [
                {
                    "autor": "Luis P.",
                    "texto": "Soy Luis P. y escribo un comentario."
                },
                {
                    "autor": "Nico Luis",
                    "texto": "Soy Nico Luis y respondo a Luis_P."
                },
                {
                    "autor": "Anti Luis troll",
                    "texto": "Soy Anti Luis troll y critico a Luis P. en este "
                    "hilo."
                },
                {
                    "autor": "Jorge Luis Cantu",
                    "texto": "Soy Jorge Luis Cantu, debería comentar sobre el "
                    "tema de Luis P.."
                },
                {
                    "autor": "ana",
                    "texto": "Soy ana, mañana te respondo Nico Luis."
                },
                {
                    "autor": "usuario_f1864eea",
                    "texto": "Cómo me puedo cambiar el nombre, no me quiero "
                    "llamar usuario_f1864eea para siempre."
                },
                {
                    "autor": "usuario del espacio al final ",
                    "texto": "Qué mala suerte que el usuario del espacio al "
                    "final tenga que dejar de escribir"
                }
            ]

            result_json = await session.call_tool(
                "Anonymize",
                arguments={
                    "payload": payload,
                    "verbose": True,
                    "return_entities": True,
                    # Muy importante: igual que en tu pipeline real
                    "treat_batch_as_one": True,
                },
            )

            for c in result_json.content:
                _print_content_item(c)


if __name__ == "__main__":
    asyncio.run(run())
