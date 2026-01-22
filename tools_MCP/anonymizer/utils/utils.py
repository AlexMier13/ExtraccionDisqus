# utils/utils.py
from __future__ import annotations

import re
from typing import Any, Mapping

# -------------------------------
# Normalización de entrada
# -------------------------------


def to_text(x: Any) -> str:
    """
    Convierte cualquier entrada (str, dict, list, tuple, set, números, bool)
    en un texto plano.

    - dict  -> concatena recursivamente los valores, separados por saltos de
               línea.
    - list/tuple/set -> concatena recursivamente los elementos, separados por
                        saltos de línea.
    - int/float/bool -> str(x)
    - None -> ""
    """
    if x is None:
        return ""
    if isinstance(x, str):
        return x
    if isinstance(x, (int, float, bool)):
        return str(x)
    if isinstance(x, dict):
        parts = []
        for v in x.values():
            t = to_text(v)
            if t:
                parts.append(t)
        return "\n".join(parts)
    if isinstance(x, (list, tuple, set)):
        parts = []
        for v in x:
            t = to_text(v)
            if t:
                parts.append(t)
        return "\n".join(parts)
    return str(x)


# -------------------------------
# Helpers genéricos de reemplazo
# -------------------------------

# Patrón base para tags de anonimización: [TIPO_1], [EMAIL_3], etc.
_ANON_TAG_PATTERN = r"\[[A-Z_]+_\d+\]"

# Para separar el texto en bloques "normales" y tokens de anonimización.
TOKEN_SPLIT_RE = re.compile(rf"({_ANON_TAG_PATTERN})")


def safe_replace_all(texto: str, original: str, reemplazo: str) -> str:
    """
    Replace whole-word occurrences of `old` with `new` in `text`.
    Word-sensitive: won't replace inside other words (e.g., "candy" won't
    become "cory").
    Preserves punctuation around words (e.g., "chips." -> "candy.").
    """
    if not original:
        return texto  # avoid degenerate behavior

    # Require that old is not immediately preceded/followed by a word char.
    # This prevents replacements inside words (e.g., "candy" won't match "and")

    patron = re.compile(rf"(?<!\w){re.escape(original)}(?!\w)")
    return patron.sub(reemplazo, texto)


def apply_map_to_text(texto: str, mapping: Mapping[str, str]) -> str:
    """
    Aplica un mapping {valor_original -> pseudónimo} sobre un texto plano,
    usando `safe_replace_all` y un pequeño postprocesado.

    Importante:
      - Se aplican primero las claves más largas para minimizar solapamientos
        (p.ej. "Nico Luis" antes que "Luis").
    """
    out = texto

    # Ordenar las claves del mapping por longitud descendente
    for original in sorted(mapping.keys(), key=len, reverse=True):
        reemplazo = mapping[original]
        out = safe_replace_all(out, original, reemplazo)

    # Normalizar saltos de línea escapados
    out = out.replace("\\n", "\n")

    # Ajuste ligero para el patrón "(responde a [TIPO_1"..."
    out = re.sub(
        rf"\(responde a ({_ANON_TAG_PATTERN})([^):])",
        r"(responde a \1):\2",
        out,
    )
    return out


def apply_map_to_json(obj: Any, mapping: Mapping[str, str]) -> Any:
    """
    Aplica un mapping {valor_original -> pseudónimo} sobre una estructura JSON
    (dict/list/tuple/anidado), reemplazando únicamente en los strings.

    - str  -> se procesa con apply_map_to_text
    - list -> se procesa cada elemento recursivamente
    - tuple -> igual que list, devolviendo tuple
    - dict -> procesa los values recursivamente
    - números/bools/None -> se devuelven tal cual
    """
    if isinstance(obj, str):
        return apply_map_to_text(obj, mapping)
    if isinstance(obj, list):
        return [apply_map_to_json(v, mapping) for v in obj]
    if isinstance(obj, tuple):
        return tuple(apply_map_to_json(v, mapping) for v in obj)
    if isinstance(obj, dict):
        return {k: apply_map_to_json(v, mapping) for k, v in obj.items()}
    return obj
