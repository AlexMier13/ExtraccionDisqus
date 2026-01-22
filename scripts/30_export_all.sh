#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p runs

TS="$(date +%F_%H%M%S)"

# 1) NDJSON (mongoexport ya saca JSON por línea)
sudo docker exec -i mcp-stack-mongo-1 mongoexport \
  --db "${MONGO_DB:-disqus_db}" \
  --collection "${MONGO_DATA_COLLECTION:-extracciones}" \
  --quiet \
| gzip -c > "runs/extracciones_full_${TS}.ndjson.gz"

# 2) JSON "array" (convertimos NDJSON -> JSON array)
zcat "runs/extracciones_full_${TS}.ndjson.gz" \
| python3 - <<'PY' > "runs/extracciones_full_${TS}.json"
import sys, json
items=[]
for line in sys.stdin:
    line=line.strip()
    if not line: 
        continue
    items.append(json.loads(line))
json.dump(items, sys.stdout, ensure_ascii=False)
PY
gzip -f "runs/extracciones_full_${TS}.json"

# 3) XLSX a partir de Mongo (usando tu plantilla)
#    Asumimos que ya tienes un script/exporter que generó extracciones_etiquetado.xlsx.
#    Si lo generas con un script Python, llámalo aquí.
if [ -f "runs/extracciones_etiquetado.xlsx" ]; then
  cp -f "runs/extracciones_etiquetado.xlsx" "runs/extracciones_etiquetado_${TS}.xlsx"
fi

echo "[OK] Exported:"
ls -lah runs/*_"${TS}".*
