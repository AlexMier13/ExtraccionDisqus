import gzip
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from openpyxl import load_workbook

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNS_DIR = REPO_ROOT / "runs"

# Entradas/salidas (puedes cambiarlas por variables de entorno si quieres)
INPUT_PATH = Path(os.getenv("INPUT_PATH", str(RUNS_DIR / "extracciones_full.ndjson.gz")))
TEMPLATE_PATH = Path(os.getenv("TEMPLATE_PATH", str(RUNS_DIR / "plantilla_etiquetado.xlsx")))
OUTPUT_PATH = Path(os.getenv("OUTPUT_PATH", str(RUNS_DIR / "extracciones_etiquetado.xlsx")))

SHEET_NAME = os.getenv("SHEET_NAME")  # None => active


def _open_maybe_gz(path: Path):
    if str(path).endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, "rt", encoding="utf-8", errors="replace")

def _iter_docs(path: Path) -> Iterable[Dict[str, Any]]:
    """
    Soporta:
    - NDJSON (.ndjson o .ndjson.gz): 1 JSON por línea
    - JSON array (.json o .json.gz): [ {...}, {...} ]
    """
    with _open_maybe_gz(path) as f:
        # saltar whitespace inicial
        first = ""
        while True:
            ch = f.read(1)
            if not ch:
                return
            if not ch.isspace():
                first = ch
                break

        if first == "[":
            # JSON array
            rest = f.read()
            arr = json.loads("[" + rest)
            for doc in arr:
                if isinstance(doc, dict):
                    yield doc
            return

        # NDJSON: volvemos al inicio del primer char
        f.seek(0)
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                doc = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(doc, dict):
                yield doc

def _tipo_sort(tipo: str) -> int:
    t = (tipo or "").strip().lower()
    if t in {"titular", "noticia", "thread"}:
        return 0
    return 1


def _get(doc: Dict[str, Any], *keys: str, default: Any = "") -> Any:
    for k in keys:
        if k in doc and doc[k] is not None:
            return doc[k]
    return default


def _as_str(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, (int, float, bool)):
        return str(v)
    return str(v)

def _build_row(doc: Dict[str, Any], headers: List[Any]) -> List[Any]:
    """
    Rellena por POSICIÓN (no por nombre) para soportar columnas duplicadas.
    """
    # Campos base desde tus docs en Mongo
    id_texto = _as_str(_get(doc, "id_texto"))
    id_anterior = _as_str(_get(doc, "id_anterior"))
    id_hilo_principal = _as_str(_get(doc, "id_hilo_principal"))
    id_hilo_secundario = _as_str(_get(doc, "id_hilo_secundario"))
    autor = _as_str(_get(doc, "autor"))
    texto = _as_str(_get(doc, "texto"))
    fuente = _as_str(_get(doc, "fuente_datos", "fuente", default=""))
    tipo_texto = _as_str(_get(doc, "tipo_texto"))
    lengua = _as_str(_get(doc, "idioma", default=""))
    fecha_hora = _as_str(_get(doc, "fecha", default=""))

    # Plantilla: 24 columnas
    # 0 id_texto
    # 1 id_anterior
    # 2 id_hilo_principal
    # 3 id_hilo_secundario
    # 4 autor
    # 5 texto
    # 6 fuente
    # 7 tipo_texto
    # 8 lengua
    # 9..19 etiquetas (vacío)
    # 20 fuente (duplicada)
    # 21 fecha_hora
    # 22 anotador
    # 23 notas
    row = [""] * len(headers)

    def put(i: int, value: Any):
        if 0 <= i < len(row):
            row[i] = value

    put(0, id_texto)
    put(1, id_anterior)
    put(2, id_hilo_principal)
    put(3, id_hilo_secundario)
    put(4, autor)
    put(5, texto)
    put(6, fuente)
    put(7, tipo_texto)
    put(8, lengua)
    put(20, fuente)
    put(21, fecha_hora)
    # anotador/notas se dejan vacíos
    return row

def main() -> None:
    if not TEMPLATE_PATH.exists():
        raise SystemExit(f"No existe la plantilla: {TEMPLATE_PATH}")
    if not INPUT_PATH.exists():
        raise SystemExit(f"No existe el dump de entrada: {INPUT_PATH}")

    wb = load_workbook(TEMPLATE_PATH)
    ws = wb[SHEET_NAME] if SHEET_NAME else wb.active

    headers = [c.value for c in ws[1]]
    if not headers or headers[0] != "id_texto":
        # No forzamos, pero avisamos
        print("[WARN] La fila 1 no parece un header esperado. Continuo igual.")

    # Borrar filas antiguas (dejamos header)
    if ws.max_row > 1:
        ws.delete_rows(2, ws.max_row - 1)

    docs = list(_iter_docs(INPUT_PATH))

    # Orden estable: por hilo, titular primero, luego por fecha
    def key(doc: Dict[str, Any]) -> Tuple[str, int, str, str]:
        hilo = _as_str(_get(doc, "id_hilo_principal"))
        tipo = _tipo_sort(_as_str(_get(doc, "tipo_texto")))
        fecha = _as_str(_get(doc, "fecha", default=""))
        idt = _as_str(_get(doc, "id_texto"))
        return (hilo, tipo, fecha, idt)

    docs.sort(key=key)

    for doc in docs:
        ws.append(_build_row(doc, headers))

    wb.save(OUTPUT_PATH)
    print(f"[OK] Exportados {len(docs)} documentos a: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()

