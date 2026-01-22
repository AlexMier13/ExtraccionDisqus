import os, gzip, json
from openpyxl import load_workbook

NDJSON_GZ = "runs/extracciones_full.ndjson.gz"
TEMPLATE = "runs/plantilla_etiquetado.xlsx"
OUT_XLSX = "runs/extracciones_etiquetado.xlsx"

# Mapeo a columnas de la plantilla
def row_from_doc(d):
    # OJO: en Mongo guardas 'tipo_texto' como 'titular'/'comentario' (minúscula)
    return [
        d.get("id_texto"),                 # id_texto
        d.get("id_anterior"),              # id_anterior
        d.get("id_hilo_principal"),        # id_hilo_principal
        d.get("id_hilo_secundario"),       # id_hilo_secundario
        d.get("autor"),                    # autor
        d.get("texto"),                    # texto
        d.get("fuente_datos") or d.get("fuente") or "disqus",   # fuente
        d.get("tipo_texto"),               # tipo_texto
        d.get("idioma") or d.get("lengua") or "es",             # lengua
        None, None, None, None, None, None, None, None, None, None, None,  # campos de anotación vacíos
        d.get("fuente_datos") or d.get("fuente") or "disqus",   # fuente (columna duplicada en tu plantilla)
        d.get("fecha") or d.get("fecha_hora"),                  # fecha_hora
        None,                            # anotador
        None,                            # notas
    ]

wb = load_workbook(TEMPLATE)
ws = wb.active
# Borra filas anteriores si hubiera datos (deja cabecera)
if ws.max_row > 1:
    ws.delete_rows(2, ws.max_row - 1)

n = 0
with gzip.open(NDJSON_GZ, "rt", encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        d = json.loads(line)
        ws.append(row_from_doc(d))
        n += 1

wb.save(OUT_XLSX)
print("Wrote rows:", n, "->", OUT_XLSX)
