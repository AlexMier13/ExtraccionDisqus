import json, gzip
from collections import defaultdict

INP = "runs/extracciones_full.ndjson.gz"
OUT = "runs/extracciones_nested_by_thread.clean.json.gz"
def load_ndjson_gz(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)

def strip_mongo_ids(obj):
    if isinstance(obj, dict):
        obj = {k: strip_mongo_ids(v) for k, v in obj.items() if k != "_id"}
        return obj
    if isinstance(obj, list):
        return [strip_mongo_ids(x) for x in obj]
    return obj

docs = [strip_mongo_ids(d) for d in load_ndjson_gz(INP)]

threads = defaultdict(list)
for d in docs:
    hp = d.get("id_hilo_principal")
    if hp:
        threads[hp].append(d)

def build_tree(thread_docs):
    titular = None
    children = defaultdict(list)

    for d in thread_docs:
        t = (d.get("tipo_texto") or "").lower()
        if t == "titular":
            titular = d
        else:
            parent = d.get("id_anterior")
            if parent:
                children[parent].append(d)

    for k in list(children.keys()):
        children[k].sort(key=lambda x: x.get("fecha") or "")

    def attach(node):
        nid = node.get("id_texto")
        node2 = dict(node)
        node2["replies"] = [attach(ch) for ch in children.get(nid, [])]
        return node2

    if not titular:
        return {"noticia": None, "comentarios": []}

    root_id = titular.get("id_texto")
    top_comments = children.get(root_id, [])
    return {"noticia": dict(titular), "comentarios": [attach(c) for c in top_comments]}

nested = []
for hp, thread_docs in sorted(threads.items()):
    nested.append({
        "id_hilo_principal": hp,
        "foro": thread_docs[0].get("foro"),
        "fuente_datos": thread_docs[0].get("fuente_datos"),
        "thread": build_tree(thread_docs),
    })

with gzip.open(OUT, "wt", encoding="utf-8") as f:
    json.dump(nested, f, ensure_ascii=False)

print("threads:", len(nested))
print("docs:", len(docs))
print("wrote:", OUT)
