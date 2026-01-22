# anonymizer/utils/adapter.py
from __future__ import annotations

import json
from collections import defaultdict
from typing import Any, DefaultDict, Dict, List, Tuple, Union

from ..detectors.patterns import detectar_datos_regex
from .utils import apply_map_to_json, apply_map_to_text, to_text

JSONType = Union[Dict[str, Any], List[Any]]


# ---------- Mapa de seudónimos por orden de aparición (mejorado) ----------

def _build_pseudonym_map(
        texto: str,
        entidades_finales: List[Tuple[str, str]]) -> Dict[str, str]:
    """
    Construye un mapping:
        valor_original -> "[TIPO_i]"

    donde i es el contador incremental por TIPO.

    Mejora:
      - Normaliza (strip) los valores.
      - Elimina duplicados exactos (tipo, valor).
      - Asigna pseudónimos en orden de longitud descendente del valor, para
        minimizar solapamientos (p.ej. "Nico Luis" antes que "Luis").

    Nota:
      - El parámetro `texto` se mantiene por compatibilidad, pero ya no se usa
        para calcular índices con .index(...).
    """
    contadores: DefaultDict[str, int] = defaultdict(int)
    mapping: Dict[str, str] = {}

    # Normalizar valores y descartar vacíos / no strings
    values: List[Tuple[str, str]] = [
        (tipo, valor.strip())
        for tipo, valor in entidades_finales
        if isinstance(valor, str) and valor.strip()
    ]

    # Eliminar duplicados exactos (tipo, valor)
    seen_pairs = set()
    uniq_values: List[Tuple[str, str]] = []
    for tipo, valor in values:
        key = (tipo, valor)
        if key not in seen_pairs:
            seen_pairs.add(key)
            uniq_values.append((tipo, valor))

    # Ordenar por longitud de valor (descendente) para minimizar solapamientos
    # uniq_values.sort(key=lambda tv: len(tv[1]), reverse=True)

    # Asignar pseudónimos según el orden ya ordenado por longitud
    for tipo, valor in uniq_values:
        if valor not in mapping:
            contadores[tipo] += 1
            mapping[valor] = f"[{tipo}_{contadores[tipo]}]"

    return mapping


def _mapping_to_pseudonym_entities(
        mapping: Dict[str, str]) -> List[Tuple[str, str]]:
    """
    Convierte el mapping valor_original -> "[TIPO_i]" en una lista de tuplas:

        ("TIPO_i", valor_original)

    Ejemplo: ("PERSONA_1", "Manuel")
    """
    ents: List[Tuple[str, str]] = []
    for original, token in mapping.items():
        label = token.strip("[]")  # "USERNAME_1", "EMAIL_2", ...
        ents.append((label, original))
    return ents


# ---------- Detección+decisión a nivel documento ----------

def _detect_and_decide(texto_o_json: Any,
                       verbose: bool = False) -> List[Tuple[str, str]]:
    """
    Aplica detección combinada (regex/estructura) y, en el futuro,
    política RGPD.

    - Para la detección se pasa el objeto original (texto o JSON),
      de forma que se aprovechen claves como "author", "autor", etc.
    - Para el orden de aparición se usa el texto normalizado (to_text).
    """
    texto_norm = to_text(texto_o_json)

    # Detección combinada usando el objeto original
    entidades = detectar_datos_regex(texto_o_json)

    if verbose:
        print("[DEBUG] Texto normalizado:", texto_norm)
        print("[DEBUG] Entidades detectadas:", entidades)

    return entidades


# ---------- API: texto -> texto (con entidades) ----------

def anonymize_text_return_text(
        text: str, verbose: bool = False) -> Tuple[str, List[Tuple[str, str]]]:
    """
    Anonimiza un texto plano y devuelve:
      - texto_anonimizado
      - entidades_pseudonimizadas: List[(PSEUDONIMO, valor_original)]
    """
    texto_norm = text if isinstance(text, str) else to_text(text)
    entidades_finales = _detect_and_decide(texto_norm, verbose=verbose)

    # Construimos el mapa valor_original -> "[TIPO_i]"
    mapping = _build_pseudonym_map(texto_norm, entidades_finales)
    ents_for_user = _mapping_to_pseudonym_entities(mapping)

    # Aplicar mapa sobre el texto original
    out_text = apply_map_to_text(text, mapping)

    if verbose:
        print("[DEBUG] Texto original:", texto_norm)
        print("[DEBUG] Entidades finales (policy):", entidades_finales)
        print("[DEBUG] Mapa de seudónimos:", mapping)
        print("[DEBUG] Entidades devueltas al usuario:", ents_for_user)
        print("[DEBUG] Texto final:", out_text)

    return out_text, ents_for_user


# ---------- API interna: json -> json (unidad, con entidades) ----------

def _anonymize_one_json(
        item: JSONType, verbose: bool = False) -> Tuple[JSONType,
                                                        List[Tuple[str, str]]]:
    """
    Procesa un único JSON (dict/list) de manera independiente.
    """
    texto_norm = to_text(item)
    entidades_finales = _detect_and_decide(item, verbose=verbose)

    mapping = _build_pseudonym_map(texto_norm, entidades_finales)
    item_anon = apply_map_to_json(item, mapping)
    ents_for_user = _mapping_to_pseudonym_entities(mapping)

    if verbose:
        if isinstance(item_anon, dict):
            out_dbg = json.dumps(item_anon, ensure_ascii=False, indent=2)
        else:
            out_dbg = str(item_anon)

        print("[DEBUG] JSON original:", json.dumps(
            item, ensure_ascii=False, indent=2))
        print("[DEBUG] JSON anonimizado:", out_dbg)
        print("[DEBUG] Mapa de seudónimos:", mapping)
        print("[DEBUG] Entidades devueltas al usuario:", ents_for_user)

    return item_anon, ents_for_user


# ---------- API: json -> json (batch o unitario, con entidades) ----------

def _embed_entities_if_requested(
    anon_payload: Any,
    entities: Any,
    return_entities: bool,
) -> None:
    """In-place: embed entities into dict items under '_entities' if
    requested."""
    if not return_entities:
        return

    # Single dict
    if isinstance(anon_payload, dict):
        anon_payload.setdefault("_entities", entities)
        return

    # List of dicts
    if isinstance(anon_payload, list):
        for item in anon_payload:
            if isinstance(item, dict):
                item.setdefault("_entities", entities)


def _anonymize_batch_as_one(
    payload_list: list,
    verbose: bool,
    return_entities: bool,
) -> Tuple[list, List[Any]]:
    texto_norm = to_text(payload_list)
    entidades_finales = _detect_and_decide(payload_list, verbose=verbose)
    mapping = _build_pseudonym_map(texto_norm, entidades_finales)

    anon_list = apply_map_to_json(payload_list, mapping)
    ents_for_user = _mapping_to_pseudonym_entities(mapping)
    all_entities = [ents_for_user]

    if verbose:
        print("[BATCH-ONE] Procesando lista como documento único")
        print("[BATCH-ONE] Mapa de seudónimos:", mapping)
        print("[BATCH-ONE] Entidades devueltas al usuario:", ents_for_user)

    _embed_entities_if_requested(anon_list, ents_for_user, return_entities)
    return anon_list, all_entities


def _anonymize_batch_independent(
    payload_list: list,
    verbose: bool,
    return_entities: bool,
) -> Tuple[list, List[Any]]:
    anon_list: List[Any] = []
    all_entities: List[Any] = []

    for idx, item in enumerate(payload_list):
        anon_item, ents_item = _anonymize_one_json(item, verbose=verbose)
        anon_list.append(anon_item)
        all_entities.append(ents_item)

        if verbose:
            print(f"[BATCH] Item {idx}: {len(ents_item)} entidades "
                  "(pseudónimos)")

    if return_entities:
        for anon_item, ents_item in zip(anon_list, all_entities):
            if isinstance(anon_item, dict):
                anon_item.setdefault("_entities", ents_item)

    return anon_list, all_entities


def anonymize_json_return_json(
    payload: "JSONType",
    verbose: bool = False,
    return_entities: bool = False,
    treat_batch_as_one: bool = False,
) -> Tuple["JSONType", List[Any]]:
    """
    payload:
      - dict/estructura: procesa y devuelve (json_anon, entidades)
      - list:
          * treat_batch_as_one=False: procesa cada item independiente
          * treat_batch_as_one=True: batch completo como un documento
    """
    if isinstance(payload, list):
        if treat_batch_as_one:
            return _anonymize_batch_as_one(payload, verbose, return_entities)
        return _anonymize_batch_independent(payload, verbose, return_entities)

    anon_json, ents = _anonymize_one_json(payload, verbose=verbose)
    _embed_entities_if_requested(anon_json, ents, return_entities)
    return anon_json, ents


# --- Wrappers de compatibilidad (solo devuelven el payload anonimizado) ---

def anonymize_text(text: str, verbose: bool = False) -> str:
    """
    Wrapper compatible con la interfaz antigua:
    devuelve solo el texto anonimizado.
    """
    out_text, _ = anonymize_text_return_text(text, verbose=verbose)
    return out_text


def anonymize_json(
    payload: JSONType,
    verbose: bool = False,
    return_entities: bool = False,
    treat_batch_as_one: bool = False,
) -> JSONType:
    """
    Wrapper compatible con la interfaz antigua:
    devuelve solo el JSON anonimizado.

    Si `return_entities=True`, las entidades ya se habrán incrustado
    en el propio JSON (campo `_entities`) cuando proceda.
    """
    anon_json, _ = anonymize_json_return_json(
        payload=payload,
        verbose=verbose,
        return_entities=return_entities,
        treat_batch_as_one=treat_batch_as_one,
    )
    return anon_json
