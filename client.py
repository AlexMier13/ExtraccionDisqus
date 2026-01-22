import asyncio
import json
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from MongoDB import tools
from MongoDB.conversations import (
    get_last_date_for_forum,
    init_news_state_from_news,
    insert_comment_thread,
)
from utils_mcp import call_tool, list_tools_from

# ----------------------------
# Config (env-first, sane defaults)
# ----------------------------

DEBUG = os.getenv("DEBUG", "false").strip().lower() in {"1", "true", "yes", "y", "on"}

LIMIT_PARENTS: Optional[int] = (
    int(os.getenv("LIMIT_PARENTS")) if os.getenv("LIMIT_PARENTS") else None
)
LIMIT_REPLIES: Optional[int] = (
    int(os.getenv("LIMIT_REPLIES")) if os.getenv("LIMIT_REPLIES") else None
)

LIMIT_THREADS: int = int(os.getenv("LIMIT_THREADS", "50"))

FORO: str = os.getenv("FORO", "el-pais-1")
SINCE: str = os.getenv("SINCE", "2025-01-01")
UNTIL: str = os.getenv("UNTIL", "2025-01-07")

DISQUS_URL: str = os.getenv("DISQUS_URL", "http://disqus:8007/sse")
ANON_URL: str = os.getenv("ANON_URL", "http://anonymizer:8009/sse")

# Tool name del anonymizer (tu cliente ha validado AnonymizeJSON)
ANON_TOOL: str = os.getenv("ANON_TOOL", "Anonymize")

RETRY_SECONDS: int = int(os.getenv("RETRY_SECONDS", str(15 * 60)))

COLLECTION_DATA: str = os.getenv("MONGO_DATA_COLLECTION", "extracciones")


def get_replies(
    comment_id: str,
    comments_list: List[dict],
    limit: int | None = None,
) -> List[dict]:
    replies = [c for c in comments_list if c.get("id_anterior") == comment_id]
    all_replies: List[dict] = []

    if limit is not None:
        replies = replies[:limit]

    for reply in replies:
        all_replies.append(reply)
        sub_replies = get_replies(reply["id"], comments_list, limit=None)
        all_replies.extend(sub_replies)
        comments_list.remove(reply)

    all_replies = all_replies[:limit] if limit is not None else all_replies
    return all_replies

# ----------------------------
# Disqus response plumbing
# ----------------------------

class DisqusResponseError(Exception):
    pass


class DisqusEmptyResponse(DisqusResponseError):
    pass


class DisqusInvalidJSON(DisqusResponseError):
    pass


@dataclass(frozen=True)
class DisqusBatch:
    status: Dict[str, Any]
    status_code: int
    rate_limited: bool
    results: List[Dict[str, Any]]
    raw_text: str


def _needs_backoff(batch: DisqusBatch) -> bool:
    return batch.status_code != 200 or batch.rate_limited


def _parse_disqus_response(res_content: Any) -> DisqusBatch:
    if not res_content:
        raise DisqusEmptyResponse("Disqus no devolvió contenido.")

    raw_text = res_content[0]  # utils_mcp devuelve List[str]
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise DisqusEmptyResponse("Respuesta vacía o sin texto desde Disqus.")

    try:
        content = json.loads(raw_text)
    except json.JSONDecodeError as e:
        raise DisqusInvalidJSON(f"Respuesta de Disqus no es JSON válido: {e}") from e

    status = content.get("status", {}) or {}
    status_code = status.get("status_code", 200)
    rate_limited = status.get("rate_limited", False)
    results = content.get("results", []) or []

    return DisqusBatch(
        status=status,
        status_code=status_code,
        rate_limited=rate_limited,
        results=results,
        raw_text=raw_text,
    )


async def _fetch_disqus_batch(current_since: Any) -> DisqusBatch:
    res_content = await call_tool(
        "Disqus-MCP",
        DISQUS_URL,
        "ListNewsWithComments",
        {
            "since": current_since,
            "until": UNTIL,
            "forum": FORO,
            "max_threads": LIMIT_THREADS,
        },
    )
    return _parse_disqus_response(res_content)
# ----------------------------
# Core processing helpers
# ----------------------------

def _resolve_base_since(collection) -> Any:
    last_date = get_last_date_for_forum(collection, FORO)
    if last_date:
        print(
            f"[Mongo] Última fecha para foro '{FORO}': {last_date} -> usando como since inicial"
        )
        return last_date

    print(f"[Mongo] No hay fecha previa para foro '{FORO}'. Usando fallback since={SINCE}")
    return SINCE


async def _ensure_tools() -> None:
    await list_tools_from("Disqus-MCP", DISQUS_URL)
    await list_tools_from("Anonymizer-MCP", ANON_URL)


def _extract_news_date(noticia: Dict[str, Any]) -> Any:
    return noticia.get("fecha") or noticia.get("timestamp")


def _get_parent_comments(
    comentarios: Sequence[Dict[str, Any]],
    thread_id: Any,
) -> List[Dict[str, Any]]:
    parents = [c for c in comentarios if c.get("id_anterior") == thread_id]
    if LIMIT_PARENTS is not None:
        parents = parents[:LIMIT_PARENTS]
    return parents
def _build_conversation(
    noticia: Dict[str, Any],
    parent: Dict[str, Any],
    remaining_comments: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    conversation = [dict(noticia)]
    conversation.append(parent)

    replies = get_replies(parent["id"], remaining_comments, limit=LIMIT_REPLIES)
    conversation.extend(replies)
    return conversation


def _filter_for_anonymizer(conversation: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{"autor": c.get("autor"), "texto": c.get("texto")} for c in conversation]


async def _call_anonymizer(filtered_conversation: List[Dict[str, Any]]) -> Any:
    # Mantiene compatibilidad: tu anonymizer ha mostrado AnonymizeJSON.
    # Si en tu servidor usáis "Anonymize", pon ANON_TOOL=Anonymize en .env.
    return await call_tool(
        "Anonymizer-MCP",
        ANON_URL,
        ANON_TOOL,
        {
            "payload": filtered_conversation,
            "verbose": False,
            "return_entities": True,
            "treat_batch_as_one": True,
        },
    )

def _parse_anonymizer_result(result_anon: Any) -> List[Dict[str, Any]]:
    anon_items: List[Dict[str, Any]] = []
    if not result_anon:
        return anon_items

    for text in result_anon:  # utils_mcp devuelve List[str]
        if not isinstance(text, str) or not text.strip():
            continue
        try:
            obj = json.loads(text)
            anon_items.append(obj)
        except Exception as e:
            print("Error parseando JSON del Anonymizer:", e)
            print("Texto problemático:", text[:500])

    return anon_items


def _apply_anonymization(
    conversation: List[Dict[str, Any]],
    anon_items: List[Dict[str, Any]],
) -> None:
    if len(anon_items) != len(conversation):
        print(
            "[WARN] Longitud distinta entre conversación y resultados anonimizados: "
            f"{len(conversation)} vs {len(anon_items)}"
        )

    for original, anon in zip(conversation, anon_items):
        if "autor" in anon and anon["autor"] is not None:
            original["autor"] = str(anon["autor"]).strip()
        if "texto" in anon and anon["texto"] is not None:
            original["texto"] = str(anon["texto"])

async def _process_parent_conversation(
    collection,
    noticia: Dict[str, Any],
    parent: Dict[str, Any],
    remaining_comments: List[Dict[str, Any]],
    *,
    debug: bool,
    _debug_state: Dict[str, Any],
    news_state_holder: Dict[str, Any],
) -> None:
    conversation = _build_conversation(noticia, parent, remaining_comments)

    if debug:
        print("\n--- Conversación ---")
        print(f"Comentario padre ID: {parent.get('id')}")
        print(f"Autor: {parent.get('autor')}")
        print(f"Texto padre: {parent.get('texto')}")
        print(f"Total mensajes en la conversación (padre + hijos): {len(conversation)}")

    filtered_conversation = _filter_for_anonymizer(conversation)
    _debug_state["filtered_conversation"] = filtered_conversation

    result_anon = await _call_anonymizer(filtered_conversation)
    _debug_state["result_anon"] = result_anon

    anon_items = _parse_anonymizer_result(result_anon)
    _apply_anonymization(conversation, anon_items)

    if debug:
        print("\nConversación anonimizada final:")
        print(json.dumps(conversation, ensure_ascii=False, indent=2))

    # Importante: init_news_state_from_news ahora UPSERTea el titular en Mongo
    if news_state_holder.get("news_state") is None:
        news_state_holder["news_state"] = init_news_state_from_news(collection, conversation[0])

    # insert_comment_thread ahora UPSERTEA comentarios con IDs estables
    insert_comment_thread(collection, news_state_holder["news_state"], conversation)

async def _process_thread_item(
    collection,
    item: Dict[str, Any],
    processed_threads: Set[Any],
    *,
    debug: bool,
    _debug_state: Dict[str, Any],
) -> Tuple[bool, Any]:
    noticia = item["noticia"]
    id_noticia = noticia["id"]
    comentarios = item["comentarios"]

    news_date = _extract_news_date(noticia)

    if id_noticia in processed_threads:
        if debug:
            print(f"[SKIP] Hilo ya procesado en este run: {id_noticia}")
        return False, news_date

    if debug:
        print("\n================ NOTICIA ================")
        print(f"ID Disqus: {id_noticia}")
        print(f"Título: {noticia.get('texto') or noticia.get('titulo')}")
        print(f"Nº comentarios totales (planos): {len(comentarios)}")

    remaining_comments = list(comentarios)
    parent_comments = _get_parent_comments(remaining_comments, id_noticia)

    if debug:
        print(f"Nº comentarios padre: {len(parent_comments)}")

    any_processed = False
    news_state_holder: Dict[str, Any] = {"news_state": None}

    for idx_parent, parent in enumerate(parent_comments, start=1):
        if debug:
            print(f"\n--- Conversación #{idx_parent} ---")
        await _process_parent_conversation(
            collection,
            noticia,
            parent,
            remaining_comments,
            debug=debug,
            _debug_state=_debug_state,
            news_state_holder=news_state_holder,
        )
        any_processed = True

    processed_threads.add(id_noticia)
    return any_processed, news_date
async def _process_batch(
    collection,
    results: List[Dict[str, Any]],
    processed_threads: Set[Any],
    current_since: Any,
    *,
    debug: bool,
    _debug_state: Dict[str, Any],
) -> Tuple[bool, Any]:
    any_processed_this_batch = False
    batch_max_date = current_since

    for item in results:
        processed, news_date = await _process_thread_item(
            collection,
            item,
            processed_threads,
            debug=debug,
            _debug_state=_debug_state,
        )
        any_processed_this_batch = any_processed_this_batch or processed

        if news_date and (batch_max_date is None or news_date > batch_max_date):
            batch_max_date = news_date

    return any_processed_this_batch, batch_max_date

def _advance_since(current_since: Any, batch_max_date: Any) -> Optional[Any]:
    if batch_max_date and batch_max_date > current_since:
        return batch_max_date
    return None


async def run() -> None:
    _debug_state: Dict[str, Any] = {
        "filtered_conversation": None,
        "result_anon": None,
    }

    db = tools.connect_to_mongo()

    try:
        collection = tools.get_collection(db, COLLECTION_DATA)

        current_since = _resolve_base_since(collection)
        processed_threads: Set[Any] = set()

        await _ensure_tools()

        while True:
            print(
                "\n[Disqus] Llamando a ListNewsWithComments since="
                f"{current_since} until={UNTIL}, max_threads={LIMIT_THREADS} ..."
            )

            try:
                batch = await _fetch_disqus_batch(current_since)
            except DisqusEmptyResponse as e:
                print(f"[ERROR] {e} Salgo.")
                break
            except DisqusInvalidJSON as e:
                print(f"[ERROR] {e}")
                break

            if DEBUG:
                print("STATUS:", batch.status)

            if not batch.results:
                if _needs_backoff(batch):
                    print(
                        f"[Disqus] status_code={batch.status_code}, "
                        f"rate_limited={batch.rate_limited}. "
                        f"La API no devolvió hilos. Reintentando en {RETRY_SECONDS}s."
                    )
                    await asyncio.sleep(RETRY_SECONDS)
                    continue

                print(
                    "[Disqus] No se devolvieron más hilos entre "
                    f"{current_since} y {UNTIL}. Fin."
                )
                break

            any_processed_this_batch, batch_max_date = await _process_batch(
                collection,
                batch.results,
                processed_threads,
                current_since,
                debug=DEBUG,
                _debug_state=_debug_state,
            )

            if _needs_backoff(batch):
                print(
                    f"[Disqus] status_code={batch.status_code}, rate_limited={batch.rate_limited}. "
                    f"Se ha procesado lo recibido. Reintentando en {RETRY_SECONDS}s."
                )
                await asyncio.sleep(RETRY_SECONDS)
                continue

            batch_count = len(batch.results)
            print(
                f"[Disqus] Batch procesado: {batch_count} hilos "
                f"(any_processed_this_batch={any_processed_this_batch})."
            )

            new_since = _advance_since(current_since, batch_max_date)
            if new_since is None:
                print("[WARN] No se pudo avanzar la fecha del batch. Fin.")
                break

            print(f"[Disqus] Avanzando since de {current_since} a {new_since} para el siguiente batch.")
            current_since = new_since

    except (TypeError, ValueError) as e:
        print(f"[ERROR] {type(e).__name__}: {e}")
        print("filtered_conversation:", _debug_state.get("filtered_conversation"))
        print("result_anon:", _debug_state.get("result_anon"))
    finally:
        tools.disconnect_from_mongo(db.client)


if __name__ == "__main__":
    asyncio.run(run())
