# disqus/API_disqus/call_disqus.py
import argparse
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Optional

import requests
from dotenv import load_dotenv

API = "https://disqus.com/api/3.0"


# ---------------------------
# Configuración base
# ---------------------------

def setup_logger():
    """Configura el logger con formato simple."""
    logging.basicConfig(
        format='[%(levelname)s] %(message)s', level=logging.INFO)
    return logging.getLogger("disqus.timestamp_export")


log = setup_logger()


def load_env_keys():
    """Carga las claves del .env (solo API_KEY y API_SECRET)."""
    load_dotenv()
    api_key = os.getenv("DISQUS_API_KEY")
    api_secret = os.getenv("DISQUS_API_SECRET")
    if not all([api_key, api_secret]):
        raise RuntimeError(
            "Faltan DISQUS_API_KEY o DISQUS_API_SECRET en el archivo .env")
    return api_key, api_secret


# ---------------------------
# Utilidades de tiempo
# ---------------------------

def parse_timestamp(ts_str: str) -> int:
    """
    Parsea un timestamp de entrada que puede ser:
      - Un entero Unix en segundos.
      - Una fecha/hora ISO (YYYY-MM-DD o YYYY-MM-DDTHH:MM:SS).

    Devuelve siempre Unix timestamp en segundos (int).
    """
    ts_str = ts_str.strip()
    # 1) Intentar entero Unix
    try:
        return int(ts_str)
    except ValueError:
        pass

    # 2) Intentar ISO
    try:
        # Permite "YYYY-MM-DD" o "YYYY-MM-DDTHH:MM:SS"
        dt = datetime.fromisoformat(ts_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except Exception as exc:
        raise ValueError(
            f"No se pudo interpretar el timestamp '{ts_str}': {exc}") from exc


def unix_to_iso(ts: int) -> str:
    """Convierte Unix timestamp (segundos) a ISO (UTC)."""
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


# ---------------------------
# Utilidades Disqus
# ---------------------------

def fetch_user_details(session: requests.Session, user_id: str,
                       api_key: str) -> dict:
    """Obtiene los detalles de un usuario de Disqus a partir de su ID."""
    url = f"{API}/users/details.json"
    params = {
        "user": user_id,
        "api_key": api_key,
    }
    r = session.get(url, params=params, timeout=30)
    r.raise_for_status()
    data = r.json()
    return data.get("response", {})


def _page_limit(max_comments: Optional[int], current_count: int) -> int:
    if max_comments is None:
        return 100
    remaining = max_comments - current_count
    return max(1, min(100, remaining))


def _build_params(
    thread_id: str,
    api_secret: str,
    limit: int,
    cursor: Optional[str],
) -> dict[str, str | int]:
    params: dict[str, str | int] = {
        "thread": thread_id,
        "api_secret": api_secret,
        "include": "approved",
        "limit": limit,
        "order": "asc",
    }
    if cursor:
        params["cursor"] = cursor
    return params


def _fetch_page_json(
    session: requests.Session,
    url: str,
    params: dict[str, str | int],
    thread_id: str,
    status: Optional[dict],
) -> Optional[dict[str, Any]]:
    try:
        r = session.get(url, params=params, timeout=30)
        r.raise_for_status()
        return r.json()
    except requests.HTTPError as e:
        status_code = e.response.status_code if e.response else None
        log.warning(
            f"Error al obtener comentarios del hilo {thread_id} "
            f"(status {status_code})."
        )
        _mark_status_on_error(status, status_code)
        return None


def _map_post(p: dict[str, Any], forum: Optional[str],
              thread_id: str) -> dict[str, Any]:
    parent = p.get("parent")
    author = p.get("author") or {}
    return {
        "id": str(p.get("id")),
        "id_anterior": str(parent) if parent else thread_id,
        "foro": forum,
        "fuente_datos": "disqus",
        "tipo_texto": "comentario",
        "metodo_extraccion": "API Disqus",
        "autor": author.get("name") or author.get("username") or "Anónimo",
        "texto": p.get("raw_message") or p.get("message") or "",
        "fecha": p.get("createdAt"),
    }


def _append_response_posts(
    posts: list[dict[str, Any]],
    response: list[dict[str, Any]],
    forum: Optional[str],
    thread_id: str,
    max_comments: Optional[int],
) -> bool:
    """Append mapped posts. Return True if max_comments was reached."""
    for p in response:
        posts.append(_map_post(p, forum, thread_id))
        if max_comments is not None and len(posts) >= max_comments:
            return True
    return False


def _next_cursor(data: dict[str, Any]) -> tuple[bool, Optional[str]]:
    cur = data.get("cursor") or {}
    has_next = bool(cur.get("hasNext"))
    return has_next, (cur.get("next") if has_next else None)


def fetch_comments_for_thread(
    session: requests.Session,
    thread_id: str,
    api_secret: str,
    thread_title: str | None = None,  # kept for compatibility; not used here
    forum: str | None = None,
    max_comments: int | None = None,
    status: dict | None = None,
) -> list[dict[str, Any]]:
    """
    Devuelve comentarios de una thread_id dada (hasta que la API deje de
    devolver más o se alcance max_comments).
    """
    url = f"{API}/threads/listPosts.json"
    cursor: Optional[str] = None
    posts: list[dict[str, Any]] = []

    while True:
        if max_comments is not None and len(posts) >= max_comments:
            break

        limit = _page_limit(max_comments, len(posts))
        params = _build_params(thread_id, api_secret, limit, cursor)

        data = _fetch_page_json(session, url, params, thread_id, status)
        if data is None:
            break

        response = data.get("response") or []
        reached_max = _append_response_posts(
            posts, response, forum, thread_id, max_comments)
        if reached_max:
            break

        has_next, cursor = _next_cursor(data)
        if not has_next:
            break

    return posts


def _build_threads_params(
    forum: str,
    api_key: str,
    since_ts: int,
    order: str,
    cursor: Optional[str],
) -> dict[str, str | int]:
    params: dict[str, str | int] = {
        "forum": forum,
        "api_key": api_key,
        "limit": 100,
        "order": order,
        "since": since_ts,
    }
    if cursor:
        params["cursor"] = cursor
    return params


def _mark_status_on_error(status: Optional[dict],
                          status_code: Optional[int]) -> None:
    if status is None:
        return
    status["status_code"] = status_code
    status["ok"] = False
    if status_code == 429:
        log.warning(
            "Límite de peticiones para hilos alcanzado; deteniendo "
            "paginación.")
        status["rate_limited"] = True


def _fetch_threads_page(
    session: requests.Session,
    url: str,
    params: dict[str, str | int],
    status: Optional[dict],
) -> Optional[dict[str, Any]]:
    try:
        r = session.get(url, params=params, timeout=30)
        r.raise_for_status()
        return r.json()
    except requests.HTTPError as e:
        status_code = e.response.status_code if e.response else None
        log.warning(f"Error al listar hilos (status {status_code}).")
        _mark_status_on_error(status, status_code)
        return None


def _thread_created_ts(thread: dict[str, Any]) -> Optional[int]:
    created_str = thread.get("createdAt")
    if not created_str:
        return None
    try:
        dt = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
    except Exception:
        return None
    return int(dt.replace(tzinfo=timezone.utc).timestamp())


def _resolve_author_name(
    session: requests.Session,
    thread: dict[str, Any],
    api_key: str,
    user_cache: dict[str, dict[str, Any]],
) -> None:
    author_id = thread.get("author")
    if not author_id:
        return

    author_id_str = str(author_id)
    user_details = user_cache.get(author_id_str)
    if user_details is None:
        try:
            user_details = fetch_user_details(session, author_id_str, api_key)
        except Exception as e:
            log.warning(
                "No se pudo obtener detalles para usuario "
                f"{author_id_str}: {e}")
            user_details = {}
        user_cache[author_id_str] = user_details

    thread["author_id"] = author_id_str
    thread["author_name"] = (
        user_details.get("name")
        or user_details.get("username")
        or author_id_str
    )


def _normalize_thread_title(thread: dict[str, Any]) -> None:
    thread["news_title"] = thread.get(
        "clean_title") or thread.get("title") or ""


def fetch_threads_between_timestamps(
    session: requests.Session,
    forum: str,
    api_key: str,
    since_ts: int,
    until_ts: int,
    order: str = "asc",
    status: dict | None = None,
):
    """
    Generador de threads creados entre dos timestamps Unix [since_ts,until_ts].

    En cuanto la fecha del hilo supera `until_ts` (en orden ascendente) se
    termina la paginación.
    """
    url = f"{API}/forums/listThreads.json"
    cursor: Optional[str] = None
    user_cache: dict[str, dict[str, Any]] = {}

    while True:
        params = _build_threads_params(forum, api_key, since_ts, order, cursor)
        data = _fetch_threads_page(session, url, params, status)
        if data is None:
            return

        for t in data.get("response") or []:
            created_ts = _thread_created_ts(t)
            if created_ts is None:
                continue

            if created_ts > until_ts:
                log.info(
                    f"Se alcanzó la fecha final ({unix_to_iso(until_ts)}); "
                    "deteniendo paginación de hilos."
                )
                return

            _resolve_author_name(session, t, api_key, user_cache)
            _normalize_thread_title(t)
            yield t

        has_next, cursor = _next_cursor(data)
        if not has_next:
            return


# ---------------------------
# Flujo principal
# ---------------------------

def get_news_and_comments_between_timestamps(
    since_ts: int,
    until_ts: int,
    forum: str,
    max_threads: int | None = None,
    max_comments: int | None = None,
):
    """
    Devuelve:
        results, last_status

    results:
    [
      {
        "noticia": { ... },
        "comentarios": [ { ... }, ... ]
      },
      ...
    ]

    last_status:
    {
      "ok": bool,
      "rate_limited": bool,
      "status_code": int | None,
      "forum": str
    }

    Args:
        max_threads: Máximo número de noticias/hilos a procesar (None = sin
        límite).
        max_comments: Máximo número de comentarios por hilo (None = todos).
    """
    api_key, api_secret = load_env_keys()
    session = requests.Session()

    last_status = {
        "ok": True,
        "rate_limited": False,
        "status_code": 200,  # asumimos OK salvo que captemos error
        "forum": forum,
    }

    log.info(
        f"Extrayendo hilos del foro '{forum}' "
        f"entre {since_ts} ({unix_to_iso(since_ts)}) y "
        f"{until_ts} ({unix_to_iso(until_ts)})..."
    )
    if max_threads is not None:
        log.info(f"Límite de hilos configurado: {max_threads}")
    if max_comments is not None:
        log.info(f"Límite de comentarios por hilo: {max_comments}")

    results = []
    count_threads = 0
    count_comments_total = 0

    for t in fetch_threads_between_timestamps(
        session=session,
        forum=forum,
        api_key=api_key,
        since_ts=since_ts,
        until_ts=until_ts,
        order="asc",
        status=last_status,
    ):
        thread_id = t.get("id")
        title = t.get("clean_title") or t.get(
            "title") or t.get("news_title") or ""
        created = t.get("createdAt", "")
        link = t.get("link", "")
        author = t.get("author_name") or None

        count_threads += 1
        log.info(f"[{count_threads}] Hilo {thread_id}: '{title}'")

        comentarios = fetch_comments_for_thread(
            session=session,
            thread_id=thread_id,
            api_secret=api_secret,
            thread_title=title,
            forum=forum,
            max_comments=max_comments,
            status=last_status,
        )
        num_comments = len(comentarios)
        count_comments_total += num_comments

        log.info(
            f" → {num_comments} comentarios en este hilo (acumulado: "
            f"{count_comments_total}).")

        noticia_json = {
            "id": thread_id,
            "foro": forum,
            "fuente_datos": "disqus",
            "tipo_texto": "Titular",
            "metodo_extraccion": "API Disqus",
            "texto": title,
            "fecha": created,
            "url": link,
            "autor": author,
        }

        results.append({
            "noticia": noticia_json,
            "comentarios": comentarios,
        })

        # Límite de hilos/noticias
        if max_threads is not None and count_threads >= max_threads:
            log.info(f"Se alcanzó el límite de hilos: {max_threads}")
            break

    log.info(
        f"✅ Finalizado. Hilos: {count_threads}, "
        f"comentarios totales: {count_comments_total}. "
        f"Rate limit: {last_status.get('rate_limited')}, "
        f"status_code: {last_status.get('status_code')}"
    )
    return results, last_status


# ---------------------------
# CLI
# ---------------------------

def main():
    parser = argparse.ArgumentParser(
        description=(
            "Extrae noticias (threads) y sus comentarios desde Disqus, "
            "entre dos timestamps (Unix o ISO), y devuelve un JSON con "
            "status + resultados."
        )
    )
    parser.add_argument(
        "--since",
        required=True,
        help="Timestamp inicial (Unix en segundos o fecha/hora ISO, p.ej. "
        "'2024-01-01' o '2024-01-01T00:00:00')",
    )
    parser.add_argument(
        "--until",
        required=True,
        help="Timestamp final (Unix en segundos o fecha/hora ISO).",
    )
    parser.add_argument(
        "--forum",
        required=True,
        help="Shortname del foro de Disqus (ej: el-pais-1)",
    )
    parser.add_argument(
        "--max-threads",
        type=int,
        default=None,
        help="Máximo número de noticias/hilos a extraer (None = sin límite).",
    )
    parser.add_argument(
        "--max-comments",
        type=int,
        default=None,
        help="Máximo número de comentarios por hilo (None = sin límite).",
    )

    args = parser.parse_args()

    since_ts = parse_timestamp(args.since)
    until_ts = parse_timestamp(args.until)

    results, last_status = get_news_and_comments_between_timestamps(
        since_ts=since_ts,
        until_ts=until_ts,
        forum=args.forum,
        max_threads=args.max_threads,
        max_comments=args.max_comments,
    )

    output = {
        "status": last_status,
        "results": results,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
