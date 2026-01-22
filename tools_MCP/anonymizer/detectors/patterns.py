# anonymizer/detectors/patterns.py
import json
import re
from typing import Any, Dict, Iterable, List, Tuple

# Asumo que esta utilidad convierte cualquier entrada a texto de manera segura
from ..utils.utils import to_text

# -------------------------------
# Configuración
# -------------------------------
TARGET_KEYS = {"author", "autor", "username", "user", "creator"}

# Prefijos comunes para teléfonos (ejemplo España)
prefijos_regex = r"(?:\+34|0034)"


# -------------------------------
# RegEx Ampliado
# -------------------------------
REGEX_PATTERNS: Dict[str, str] = {
    # Mención tipo @usuario
    # Permite letras, números, _, . y -
    "MENTION": r"(?<!\w)(@[\w\.-]{3,30})\b",

    # Coincidencias de "author"/"autor"/... dentro de texto (JSON embebido)
    # Captura desde la primera comilla del valor hasta la primera comilla+coma:
    # "autor": "Lo que sea, incluso \"comillas\" internas",
    "JSON_KEY_VALUE": (
        # "author" / "autor" / ...
        r'["\'](?:' + "|".join(TARGET_KEYS) + r')["\']'
        r'\s*:\s*'
        # valor hasta la primera ", o ',
        r'["\'](.*?)["\'],'
    ),

    # Email estándar
    "EMAIL": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",

    # Teléfono español (móvil), con o sin prefijo, permitiendo espacios/guiones
    "PHONE": rf"""\b(
        (?:{prefijos_regex})?\s?(?:[679]\d{{2}}[\s\-]?\d{{3}}[\s\-]?\d{{3}})
        |
        (?:[679]\d{{8}})
    )\b""",

    # Fecha: DD/MM/AAAA, AA-MM-DD, etc., con / o -
    "DATE": (
        r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|"
        r"\d{4}[/-]\d{1,2}[/-]\d{1,2})\b"
    ),

    # URL: http:// o https://
    "URL": r"https?://[^\s]+",

    # IBAN ES o tarjeta de crédito genérica (4 grupos de 4 dígitos)
    "BANK": (
        r"\b(?:ES\d{2}\s?\d{4}\s?\d{4}\s?\d{2}\s?\d{10}|"
        r"\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{4})\b"
    ),

    # Matrícula moderna española (4 dígitos + 3 letras sin vocales)
    "PLATE": r"\b\d{4}\s?[B-DF-HJ-NP-TV-Z]{3}\b",

    # Matrícula antigua (e.g., M-1234-AB)
    "PLATE_OLD": r"\b[A-Z]{1,2}-\d{1,4}-[A-Z]{1,2}\b",
}


# -------------------------------
# Helpers
# -------------------------------

def _maybe_parse_json(text: str) -> Any:
    """
    Intenta hacer json.loads si parece JSON (empieza por { o [).
    Si falla, devuelve el texto original.
    """
    text = text.strip()
    if not text:
        return text

    if text[0] in "{[":
        try:
            return json.loads(text)
        except Exception:
            return text
    return text


def _detectar_autor_en_estructura(obj: Any) -> List[Tuple[str, str]]:
    """
    Recorre diccionarios y listas buscando claves específicas (author, user...)
    Devuelve una lista de tuplas ("USERNAME", "ValorEncontrado").
    """
    resultados: List[Tuple[str, str]] = []

    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and k.lower() in TARGET_KEYS:
                if isinstance(v, str) and v.strip():
                    resultados.append(("USERNAME", v.strip()))

            # Recursión sobre el valor
            resultados.extend(_detectar_autor_en_estructura(v))

    elif isinstance(obj, (list, tuple, set)):
        for item in obj:
            resultados.extend(_detectar_autor_en_estructura(item))

    return resultados


# -------------------------------
# API Principal
# -------------------------------

_GROUP1_PATTERNS = {"MENTION", "JSON_KEY_VALUE"}


def _object_for_structural_detection(texto_o_json: Any) -> Any:
    """If input is a JSON string, parse it; otherwise return as-is."""
    if not isinstance(texto_o_json, str):
        return texto_o_json

    maybe_parsed = _maybe_parse_json(texto_o_json)
    return maybe_parsed if not isinstance(maybe_parsed, str) else texto_o_json


def _iter_regex_hits(texto: str) -> Iterable[Tuple[str, str]]:
    """Yield (tipo, valor) pairs found by regex patterns."""
    common_flags = re.IGNORECASE | re.VERBOSE

    for nombre_patron, regex in REGEX_PATTERNS.items():
        flags = common_flags | (
            re.DOTALL if nombre_patron == "JSON_KEY_VALUE" else 0)
        group_index = 1 if nombre_patron in _GROUP1_PATTERNS else 0

        for match in re.finditer(regex, texto, flags=flags):
            valor = match.group(group_index)
            if valor:
                tipo = nombre_patron
                if nombre_patron in _GROUP1_PATTERNS:
                    tipo = "USERNAME"
                yield (tipo, valor.strip())


def _dedupe_pairs(pairs: Iterable[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """Stable dedupe by (type, cleaned_value)."""
    seen = set()
    out: List[Tuple[str, str]] = []
    for t, v in pairs:
        key = (t, v.strip())
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def detectar_datos_regex(texto_o_json: Any) -> List[Tuple[str, str]]:
    """
    Detecta:
      - USERNAME (a partir de claves JSON y menciones @usuario)
      - EMAIL
      - PHONE
      - DATE
      - URL
      - BANK
      - PLATE
      - PLATE_OLD

    Acepta dict/list (JSON ya parseado), string JSON (intenta parsearlo) o
    texto plano.
    """
    resultados: List[Tuple[str, str]] = []

    obj_for_struct = _object_for_structural_detection(texto_o_json)
    if isinstance(obj_for_struct, (dict, list, tuple, set)):
        resultados.extend(_detectar_autor_en_estructura(obj_for_struct))

    texto = to_text(texto_o_json)
    resultados.extend(_iter_regex_hits(texto))

    return _dedupe_pairs(resultados)


# -------------------------------
# Tests básicos
# -------------------------------
if __name__ == "__main__":
    # Caso 1: texto plano con menciones y JSON como string
    texto_prueba = """
    Hola @JuanPerez, ¿has visto el comentario?
    Metadatos: "author": "Maria García", "user": "admin_sys",
    Otro: "autor": "Anda que...", "creator": "Sin\"novedad\"_en_el_Alcazar.",
    Otro más: "autor": "Marco Polo -",
    Email: ana@example.com
    Tel: +34 678 123 456
    Fecha: 01/12/2024
    URL: https://ejemplo.com/path?query=1
    IBAN: ES12 1234 5678 90 1234567890
    Matricula nueva: 1234 BCD
    Matricula vieja: M-1234-AB
    """

    # Caso 2: estructura JSON real
    json_prueba = [
        {
            "thread_id": "123",
            "author": "Pedro Lopez",
            "comment": "Hola mundo",
            "meta": {
                "creator": "SystemBot"
            }
        },
        {
            "user": "Ana_88",
            "email": "ana@gmail.com",
            "replies": [
                {"autor": "Luis V.", "msg": "Reply"}
            ],
            "profile": {
                "username": "@ana_88"
            }
        }
    ]

    print("--- Detección en TEXTO ---")
    for t, v in detectar_datos_regex(texto_prueba):
        print(f"[{t}] -> {v}")

    print("\n--- Detección en JSON ---")
    for t, v in detectar_datos_regex(json_prueba):
        print(f"[{t}] -> {v}")
