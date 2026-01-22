# MongoDB/annotations.py
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Hashable, List, Mapping, Optional, Sequence

from .tools import insert_into_collection, next_id_anotacion


def _parse_bool(value: Any) -> bool | None:
    """
    Convierte valores tipo 'True'/'False', 1/0, 'sí'/'no', etc. en bool.
    Devuelve None si no se reconoce.
    """
    if isinstance(value, bool):
        return value
    if value is None:
        return None

    s = str(value).strip().lower()
    if s in {"true", "1", "t", "yes", "y", "si", "sí"}:
        return True
    if s in {"false", "0", "f", "no", "n"}:
        return False
    return None


def _parse_datetime(value: Any) -> datetime | None:
    """
    Intenta convertir un valor a datetime. Si no puede, devuelve None.
    Acepta:
      - datetime
      - pandas.Timestamp
      - str ISO 'YYYY-MM-DD' o 'YYYY-MM-DDTHH:MM:SS'
    """
    if value is None:
        return None

    # pandas.Timestamp
    if hasattr(value, "to_pydatetime"):
        try:
            return value.to_pydatetime()
        except Exception:
            pass

    if isinstance(value, datetime):
        return value

    try:
        return datetime.fromisoformat(str(value))
    except Exception:
        return None


OPTIONAL_STR_FIELDS = [
    "entidad_objetivo",
    "tipo_entidad",
    "sentimiento",
    "tipo_no_literalidad",
    "emocion",
    "tema",
    "tipo_ofensa",
    "notas",
]

OPTIONAL_BOOL_FIELDS = [
    "literalidad",
    "ofensivo",
]


def _require_nonempty_str(row: Mapping[Hashable, Any], key: str) -> str:
    value = row.get(key)
    svalue = "" if value is None else str(value).strip()
    if not svalue:
        raise ValueError(f"La fila no contiene un '{key}' válido.")
    return svalue


def _row_str(row: Mapping[Hashable, Any], key: str) -> Optional[str]:
    value = row.get(key)
    if value is None:
        return None
    s = str(value).strip()
    return s if s else None


def _id_anotacion_from_row_or_new(
    row: Mapping[Hashable, Any],
    collection,
) -> str:
    existing = _row_str(row, "id_anotacion")
    return existing if existing is not None else next_id_anotacion(collection)


def _fecha_anotacion_from_row_or_now(row: Mapping[Hashable, Any]) -> datetime:
    raw_fecha = row.get("fecha_anotacion")
    dt = _parse_datetime(raw_fecha)
    return dt if dt is not None else datetime.now(timezone.utc)


def _apply_optional_str_fields(
    doc: Dict[str, Any],
    row: Mapping[Hashable, Any],
    fields: list[str],
) -> None:
    for field in fields:
        value = _row_str(row, field)
        if value is not None:
            doc[field] = value


def _apply_optional_bool_fields(
    doc: Dict[str, Any],
    row: Mapping[Hashable, Any],
    fields: list[str],
) -> None:
    for field in fields:
        b = _parse_bool(row.get(field))
        if b is not None:
            doc[field] = b


def build_annotation_doc_from_row(
    row: Mapping[Hashable, Any],
    collection,
) -> Dict[str, Any]:
    id_texto = _require_nonempty_str(row, "id_texto")
    anotador = _require_nonempty_str(row, "anotador")

    doc: Dict[str, Any] = {
        "id_texto": id_texto,
        "anotador": anotador,
        "id_anotacion": _id_anotacion_from_row_or_new(row, collection),
        "fecha_anotacion": _fecha_anotacion_from_row_or_now(row),
    }

    _apply_optional_str_fields(doc, row, OPTIONAL_STR_FIELDS)
    _apply_optional_bool_fields(doc, row, OPTIONAL_BOOL_FIELDS)

    return doc


def insert_annotation_from_row(
    collection,
    row: Mapping[Hashable, Any],
) -> str:
    """
    Construye el documento de anotación desde una fila y lo inserta en Mongo.
    Devuelve el _id insertado.
    """
    doc = build_annotation_doc_from_row(row, collection)
    return insert_into_collection(collection, doc)


def insert_annotations_from_records(
    collection,
    records: Sequence[Mapping[Hashable, Any]],
) -> List[Any]:
    """
    Inserta en bloque una lista de filas (dicts) como anotaciones.

    Cada elemento de `records` suele ser un dict proveniente de:
        df.to_dict(orient="records")
    """
    inserted_ids: List[str] = []
    for row in records:
        _id = insert_annotation_from_row(collection, row)
        inserted_ids.append(_id)
    return inserted_ids
