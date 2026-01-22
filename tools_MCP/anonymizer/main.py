# anonymizer/main.py
from __future__ import annotations

from typing import Any, Dict, List, Union

from mcp.server.fastmcp import FastMCP

from .utils.adapter import anonymize_json, anonymize_text

# mcp = FastMCP("Anonymizer-MCP", host="127.0.0.1", port=8009)
mcp = FastMCP("Anonymizer-MCP", host="0.0.0.0", port=8009)

JSONType = Union[Dict[str, Any], List[Any]]


@mcp.tool()
def Anonymize(payload: JSONType | str,  verbose: bool = False,
              return_entities: bool = False,
              treat_batch_as_one: bool = False) -> Any:
    """
    Anonimiza un payload que puede ser texto plano (str) o JSON arbitrario
    (dict/list anidados).
    Args:
        payload: str o dict/list anidados con strings.
        verbose: Trazas internas del pipeline/policy.
        return_entities: Si True, incluye la lista de entidades decididas a
        nivel documento.
        treat_batch_as_one:
            - False (por defecto): si payload es lista, cada elemento se
            procesa de forma independiente.
            - True: si payload es lista, se procesa toda la lista como un
            único documento
              (útil para hilos completos donde quieres un mapa de seudónimos
              global).
    Returns:
        Mismo formato que el input (str o dict/list anidados) con las cadenas
        de texto anonimizadas.
    """
    if isinstance(payload, str):
        return anonymize_text(payload, verbose=verbose)
    else:
        return anonymize_json(
            payload,
            verbose=verbose,
            return_entities=return_entities,
            treat_batch_as_one=treat_batch_as_one,
        )


if __name__ == "__main__":
    # Transporte SSE por defecto
    mcp.run(transport="sse")
