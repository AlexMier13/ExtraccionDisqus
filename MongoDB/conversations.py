# MongoDB/conversations.py
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


def _first_non_empty_str(*values: Any) -> str:
    for v in values:
        if isinstance(v, str) and v.strip():
            return v.strip()
        if v:
            return str(v)
    return ""


def _safe_minlength_text(text: str, fallback: str = "[TEXTO_VACIO]") -> str:
    return text if text else fallback


def _apply_optional_fields(target: Dict[str, Any], source: dict) -> None:
    mappings = [
        ("fecha", ("fecha", "timestamp")),
        ("foro", ("foro",)),
        ("autor", ("autor",)),
        ("url", ("url", "link")),
        ("metodo_extraccion", ("metodo_extraccion",)),
    ]
    for target_key, source_keys in mappings:
        value = _first_non_empty_str(*(source.get(k) for k in source_keys))
        if value:
            target[target_key] = value


_AUTOR_RE = re.compile(r"^\[USERNAME_\d+\]$")

def is_valid_autor(autor: Any) -> bool:
    return isinstance(autor, str) and bool(_AUTOR_RE.fullmatch(autor))


def _validated_autor(comment: dict) -> Optional[str]:
    autor = comment.get("autor")
    if autor is None:
        return None

    autor_clean = autor.strip()
    if is_valid_autor(autor_clean):
        return autor_clean

    raise ValueError("'autor' no cumple el formato [USERNAME_n]:", autor)


def _normalize_comment_text(comment: dict) -> str:
    texto = comment.get("texto") or ""
    return texto if texto else " "  # minLength=1


def _resolve_foro(foro_state: Optional[str], comment: dict) -> Optional[str]:
    return foro_state or (comment.get("foro") or None)


def _mongo_parent_id(disqus_parent_id: Optional[str], disqus_to_mongo: Dict[str, str]) -> Optional[str]:
    if disqus_parent_id is None:
        return None
    return disqus_to_mongo.get(str(disqus_parent_id))

def _build_comment_doc(
    *,
    comment: dict,
    comment_id_texto: str,
    mongo_parent_id: str,
    id_hilo_principal: str,
    id_hilo_secundario: str,
    idioma: str,
    fuente_datos: str,
    foro_state: Optional[str],
) -> Dict[str, Any]:
    doc: Dict[str, Any] = {
        "id_texto": comment_id_texto,
        "id_anterior": mongo_parent_id,
        "id_hilo_principal": id_hilo_principal,
        "id_hilo_secundario": id_hilo_secundario,
        "tipo_texto": "comentario",
        "texto": _normalize_comment_text(comment),
        "idioma": idioma,
        "fuente_datos": fuente_datos,

        # trazabilidad
        "id_origen": str(comment["id"]),
        "disqus_post_id": str(comment["id"]),
    }

    fecha = comment.get("fecha")
    if fecha:
        doc["fecha"] = fecha

    foro = _resolve_foro(foro_state, comment)
    if foro:
        doc["foro"] = foro

    autor = _validated_autor(comment)
    if autor is not None:
        doc["autor"] = autor

    metodo_extraccion = comment.get("metodo_extraccion")
    if metodo_extraccion:
        doc["metodo_extraccion"] = metodo_extraccion

    # si hay padre disqus real (reply), guardarlo
    if comment.get("id_anterior") is not None:
        doc["disqus_parent_id"] = str(comment["id_anterior"])

    return doc
def init_news_state_from_news(
    collection,
    noticia: dict,
    idioma: str = "es",
    fuente_datos: str = "disqus",
) -> Dict[str, Any]:
    """
    Inserta (upsert) la noticia en Mongo como raíz del hilo y devuelve
    el estado para encadenar comentarios.
    IDs estables/visuales:
      - id_hilo_principal = N_<thread_id_disqus>
      - id_texto_noticia = N_<thread_id_disqus>
    """
    disqus_thread_id = str(noticia["id"])
    id_hilo_principal = f"N_{disqus_thread_id}"
    id_texto_noticia = id_hilo_principal

    texto_raw = _first_non_empty_str(
        noticia.get("texto"),
        noticia.get("titulo"),
        noticia.get("news_title"),
    )
    texto_noticia = _safe_minlength_text(texto_raw, fallback="[TEXTO_VACIO]")

    news_doc: Dict[str, Any] = {
        "id_texto": id_texto_noticia,
        "id_hilo_principal": id_hilo_principal,
        "tipo_texto": "titular",
        "texto": texto_noticia,
        "idioma": idioma,
        "fuente_datos": fuente_datos,

        # trazabilidad
        "id_origen": disqus_thread_id,
        "disqus_thread_id": disqus_thread_id,
    }

    _apply_optional_fields(news_doc, noticia)

    # Upsert para no duplicar titulares al procesar varios padres del mismo hilo
    collection.update_one(
        {"id_texto": id_texto_noticia, "foro": news_doc.get("foro"), "fuente_datos": fuente_datos},
        {"$setOnInsert": news_doc},
        upsert=True,
    )

    return {
            "id_hilo_principal": id_hilo_principal,
            "id_texto_noticia": id_texto_noticia,
            "foro": noticia.get("foro"),
            # Mapping estable de Disqus->Mongo IDs
            "disqus_to_mongo": {disqus_thread_id: id_texto_noticia},
        }


def insert_comment_thread(
    collection,
    news_state: Dict[str, Any],
    conversation: List[dict],
    idioma: str = "es",
    fuente_datos: str = "disqus",
) -> None:
    """
    Inserta (upsert) comentarios/replies de una conversación:
      conversation[0] = noticia (titular, ya upserted)
      conversation[1:] = comentarios (padre + replies)
    """
    if len(conversation) < 2:
        return
    id_hilo_principal: str = news_state["id_hilo_principal"]
    disqus_to_mongo: Dict[str, str] = news_state["disqus_to_mongo"]
    foro_state: Optional[str] = news_state.get("foro")
    id_texto_noticia: str = news_state["id_texto_noticia"]

    # Subhilo estable: basado en el ID del comentario padre (conversation[1])
    parent_disqus_post_id = str(conversation[1]["id"])
    id_hilo_secundario = f"H_{parent_disqus_post_id}"

    for comment in conversation[1:]:
        disqus_post_id = str(comment["id"])
        disqus_parent_id = comment.get("id_anterior")
        disqus_parent_id_str = str(disqus_parent_id) if disqus_parent_id is not None else None

        mongo_parent_id = _mongo_parent_id(disqus_parent_id_str, disqus_to_mongo)
        if mongo_parent_id is None:
            # Si el padre aún no está mapeado, no insertamos este nodo.
            continue

        comment_id_texto = f"T_{disqus_post_id}"

        # Guardrail anti-bucle: nunca permitir self-parent
        if mongo_parent_id == comment_id_texto:
            mongo_parent_id = id_texto_noticia

        comment_doc = _build_comment_doc(
            comment=comment,
            comment_id_texto=comment_id_texto,
            mongo_parent_id=mongo_parent_id,
            id_hilo_principal=id_hilo_principal,
            id_hilo_secundario=id_hilo_secundario,
            idioma=idioma,
            fuente_datos=fuente_datos,
            foro_state=foro_state,
        )
         # Upsert para permitir re-ejecuciones sin duplicar
        collection.update_one(
            {"id_texto": comment_id_texto, "foro": comment_doc.get("foro"), "fuente_datos": fuente_datos},
            {"$set": comment_doc},
            upsert=True,
        )

        # Guardar mapping para que replies posteriores puedan resolver parent
        disqus_to_mongo[disqus_post_id] = comment_id_texto

def get_last_date_for_forum(collection, foro: str) -> Optional[str]:
    """
    Devuelve la última fecha almacenada para un foro,
    considerando SOLO documentos tipo_texto = "titular".
    """
    doc = collection.find_one(
        {
            "foro": foro,
            "tipo_texto": "titular",
            "fecha": {"$exists": True, "$type": "string"},
        },
        sort=[("fecha", -1)],
        projection={"fecha": 1, "_id": 0},
    )
    return doc["fecha"] if doc else None


def group_by_autor(collection) -> Dict[str, List[str]]:
    autor_map: Dict[str, List[str]] = {}

    cursor = collection.find(
        {
            "autor": {"$exists": True, "$type": "string"},
            "id_texto": {"$exists": True, "$type": "string"},
        },
        projection={"autor": 1, "id_texto": 1, "_id": 0},
    )

    for doc in cursor:
        autor = doc["autor"]
        id_texto = doc["id_texto"]
        autor_map.setdefault(autor, []).append(id_texto)

    return autor_map

