# MongoDB/tools.py
import json
import os
from typing import Any, Dict

from bson import json_util
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()

# 1. Obtener valores del .env
MONGO_URI = os.getenv("MONGO_URI")
MONGO_DB = os.getenv("MONGO_DB")
MONGO_DATA_COLLECTION = os.getenv("MONGO_DATA_COLLECTION")
MONGO_ANNOTATION_COLLECTION = os.getenv("MONGO_ANNOTATION_COLLECTION")

if not MONGO_URI or not MONGO_DB or not MONGO_DATA_COLLECTION:
    raise ValueError("Faltan variables de entorno en el archivo .env")


# ============================
# Conexión y gestión de colecciones
# ============================

def connect_to_mongo():
    """Función para conectar a MongoDB y retornar la BD."""
    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB]
    print("Conectado a MongoDB.")
    return db


def disconnect_from_mongo(client):
    """Función para desconectar de MongoDB."""
    print("Desconectando de MongoDB...")
    client.close()


def create_collection(
    db,
    collection_name: str | None = MONGO_DATA_COLLECTION,
    json_schema=None,
    validation_level: str = "strict",
    validation_action: str = "error",
):
    """
    Crea una colección si no existe. Si se pasa json_schema,
    se añade como validador ($jsonSchema).
    """
    if collection_name not in db.list_collection_names():
        options: Dict[str, Any] = {}
        if json_schema is not None:
            options["validator"] = {"$jsonSchema": json_schema}
            options["validationLevel"] = validation_level
            options["validationAction"] = validation_action

        db.create_collection(collection_name, **options)
        print(f"Colección '{collection_name}' creada.")
    else:
        print(f"Colección '{collection_name}' ya existe.")
    return db[collection_name]


def drop_collection(db, collection_name: str | None = MONGO_DATA_COLLECTION):
    """Función para eliminar una colección."""
    db.drop_collection(collection_name)
    print(f"Colección '{collection_name}' eliminada.")


def get_collection(db, collection_name: str | None = MONGO_DATA_COLLECTION):
    """Función para obtener la colección especificada."""
    return db[collection_name]


def get_info_from_collection(
        db, collection_name: str | None = MONGO_DATA_COLLECTION):
    """Función para obtener información de la colección basado en una
    consulta."""
    return db.command(
        "listCollections",
        filter={"name": collection_name})["cursor"]["firstBatch"][0]


# ============================
# Operaciones CRUD genéricas
# ============================

def insert_into_collection(collection, data):
    """Función para insertar un documento en la colección."""
    result = collection.insert_one(data)
    return result.inserted_id


def get_values_from_collection(collection, query=None, projection=None):
    """Función para obtener documentos de la colección basado en una
    consulta."""
    if query is None:
        query = {}
    return list(collection.find(query, projection))


def get_last_value_from_collection(
    collection,
    projection=None,
    sort_field: str = "id",
    descending: bool = True,
):
    """Función para obtener el último documento de la colección basado en un
    campo de ordenamiento."""
    sort_order = -1 if descending else 1
    return collection.find_one(sort=[(sort_field, sort_order)],
                               projection=projection)


def get_by_id(collection, id_value, projection=None):
    """Función para obtener un documento por su ID lógico (campo 'id')."""
    return collection.find_one({"id": id_value}, projection=projection)


def update_one_in_collection(collection, query, update_data, upsert: bool = False):
    return collection.update_one(
        query,
        {"$set": update_data},
        upsert=upsert,
    )


def update_many_in_collection(collection, query, update_data):
    """Actualizar múltiples documentos."""
    return collection.update_many(query, {"$set": update_data})


def delete_one_from_collection(collection, query):
    """Eliminar un único documento de la colección."""
    return collection.delete_one(query)


def delete_many_from_collection(collection, query):
    """Eliminar múltiples documentos."""
    return collection.delete_many(query)


# ============================
# Generación de IDs legibles
# ============================

def next_id(collection, field_name: str, prefix: str, base_query=None) -> str:
    """
    Genera el siguiente ID con formato '<prefix>-<numero>' para un campo dado.

    - field_name: nombre del campo (ej. 'id_texto', 'id_hilo_principal',
                  'id_hilo_secundario')
    - prefix: prefijo del ID (ej. 'T', 'N', 'H', 'A')
    - base_query: filtro adicional para limitar el cálculo del máximo
                  (ej. solo documentos de un hilo concreto).
    """
    query = base_query.copy() if base_query else {}
    query[field_name] = {"$regex": f"^{prefix}-\\d+$"}

    max_num = 0
    for doc in collection.find(query, {field_name: 1, "_id": 0}):
        value = doc.get(field_name)
        if not isinstance(value, str):
            continue
        parts = value.split("-", 1)
        if len(parts) != 2:
            continue
        try:
            num = int(parts[1])
        except ValueError:
            continue
        if num > max_num:
            max_num = num

    return f"{prefix}-{max_num + 1 if max_num > 0 else 1}"


def next_id_texto(collection) -> str:
    """Devuelve el siguiente id_texto global: T-1, T-2, T-3, ..."""
    return next_id(collection, field_name="id_texto", prefix="T")


def next_id_hilo_principal(collection) -> str:
    """Devuelve el siguiente id_hilo_principal: N-1, N-2, N-3, ..."""
    return next_id(collection, field_name="id_hilo_principal", prefix="N")


def next_id_hilo_secundario(collection, id_hilo_principal: str) -> str:
    """
    Devuelve el siguiente id_hilo_secundario dentro de un hilo principal dado.
    Es decir, H-1, H-2, ... pero filtrando por ese id_hilo_principal.
    """
    base_query = {"id_hilo_principal": id_hilo_principal}
    return next_id(collection, field_name="id_hilo_secundario", prefix="H",
                   base_query=base_query)


def next_id_anotacion(collection) -> str:
    """
    Devuelve el siguiente id_anotacion global: A-1, A-2, A-3, ...
    """
    return next_id(collection, field_name="id_anotacion", prefix="A")


# ============================
# Exportación
# ============================

def apply_schema_defaults(docs, schema_fields):
    """
    Dado un conjunto de documentos y los campos del schema,
    añade cualquier campo faltante como cadena vacía "".
    """
    normalized_docs = []

    for doc in docs:
        new_doc = {}
        for field in schema_fields:
            new_doc[field] = doc.get(field, "")
        normalized_docs.append(new_doc)

    return normalized_docs


def export_collection(
    collection,
    export_type: str = "json",
    file_path: str | None = None,
    query=None,
    projection=None,
    json_schema=None,
):
    """
    Exporta documentos de una colección a JSON, CSV o XLSX, aplicando query,
    proyección y rellenando campos faltantes según json_schema.
    """
    import pandas as pd

    export_type = export_type.lower()
    if export_type not in {"json", "csv", "xlsx"}:
        raise ValueError("export_type debe ser 'json', 'csv' o 'xlsx'.")

    if query is None:
        query = {}

    # Obtener documentos
    docs = get_values_from_collection(
        collection, query=query, projection=projection)

    # Obtener lista completa de campos del esquema
    schema_fields = None
    if json_schema is not None:
        schema_fields = list(json_schema.get("properties", {}).keys())

    # Normalizar para incluir campos vacíos
    if schema_fields:
        docs = apply_schema_defaults(docs, schema_fields)

    # Ruta por defecto
    if file_path is None:
        base_name = collection.name
        file_path = f"{base_name}.{export_type}"

    directory = os.path.dirname(file_path)
    if directory and not os.path.exists(directory):
        os.makedirs(directory, exist_ok=True)

    # Export JSON
    if export_type == "json":
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(json_util.dumps(docs, ensure_ascii=False, indent=4))
        print(f"Exportado a JSON: {file_path}")
        return file_path

    # Export CSV/XLSX con pandas
    df = pd.json_normalize(docs)

    if export_type == "csv":
        df.to_csv(file_path, index=False)
        print(f"Exportado a CSV: {file_path}")
    else:
        df.to_excel(file_path, index=False)
        print(f"Exportado a XLSX: {file_path}")

    return file_path


# ============================
# Ejemplos / utilidades
# ============================

def insert_basic_example(collection, same_thread: bool = False):
    """Inserta un ejemplo básico válido según el jsonSchema de datos."""
    # 1) id_texto: T-{numero} global
    new_id_texto = next_id_texto(collection)

    if same_thread:
        # 2A) Continuar en el mismo hilo: usamos el último documento como
        # referencia
        last_doc = collection.find_one(
            sort=[("id_texto", -1)],
            projection={"id_hilo_principal": 1,
                        "id_hilo_secundario": 1, "_id": 0},
        )

        if last_doc and "id_hilo_principal" in last_doc:
            id_hilo_principal = last_doc["id_hilo_principal"]

            new_hs = next_id(
                collection,
                field_name="id_hilo_secundario",
                prefix="H",
                base_query={"id_hilo_principal": id_hilo_principal},
            )
            id_hilo_secundario = new_hs
        else:
            # Si no hay documentos, comportarse como hilo nuevo
            id_hilo_principal = next_id(collection, "id_hilo_principal", "N")
            id_hilo_secundario = "H-1"
    else:
        # 2B) Hilo nuevo: N-{n} y H-1
        id_hilo_principal = next_id(collection, "id_hilo_principal", "N")
        id_hilo_secundario = "H-1"

    # 3) Crear documento Titular
    doc = {
        "id_texto": new_id_texto,
        "id_hilo_principal": id_hilo_principal,
        "tipo_texto": "Titular",
        "texto": "Esto es una noticia.",
        "idioma": "es",
        "fecha": "2024-01-01T12:00:00",
    }

    inserted_id = insert_into_collection(collection, doc)

    # Añadir un comentario para esa noticia
    new_id = next_id_texto(collection)

    comment_doc = {
        "id_texto": new_id,
        "id_hilo_principal": id_hilo_principal,
        "id_hilo_secundario": id_hilo_secundario,
        "tipo_texto": "comentario",
        "texto": "Este es un comentario.",
        "idioma": "es",
        "fecha": "2024-01-01T12:05:00",
    }
    insert_into_collection(collection, comment_doc)
    return inserted_id


def value_counts_unique_values(collection, field_name: str):
    """
    Devuelve un diccionario con el conteo de valores únicos
    para un campo específico en la colección.
    """
    pipeline = [
        {"$group": {"_id": f"${field_name}", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
    ]
    results = collection.aggregate(pipeline)
    return {doc["_id"]: doc["count"] for doc in results}


# ============================
# Script de inicialización
# ============================
if __name__ == "__main__":
    print("Conectando a MongoDB...")
    db = connect_to_mongo()
    print(MONGO_DATA_COLLECTION)
    print(MONGO_ANNOTATION_COLLECTION)

    json_schema_file = "MongoDB/json_data_schema.json"
    with open(json_schema_file, "r", encoding="utf-8") as file:
        raw_schema = json.load(file)

    json_schema = raw_schema["validator"]["$jsonSchema"]
    validation_level = raw_schema.get("validationLevel", "strict")
    validation_action = raw_schema.get("validationAction", "error")

    # drop_collection(db, MONGO_DATA_COLLECTION)
    # Crear colección con esquema JSON
    collection_data = create_collection(
        db,
        MONGO_DATA_COLLECTION,
        json_schema=json_schema,
        validation_level=validation_level,
        validation_action=validation_action
    )

    print("Conexión exitosa a la colección:", MONGO_DATA_COLLECTION)

    json_schema_file = "MongoDB/json_annotation_schema.json"
    with open(json_schema_file, "r", encoding="utf-8") as file:
        raw_schema = json.load(file)

    json_schema = raw_schema["validator"]["$jsonSchema"]
    validation_level = raw_schema.get("validationLevel", "strict")
    validation_action = raw_schema.get("validationAction", "error")

    collection_ann = create_collection(
        db,
        MONGO_ANNOTATION_COLLECTION,
        json_schema=json_schema,
        validation_level=validation_level,
        validation_action=validation_action
    )

    print("Conexión exitosa a la colección:", MONGO_ANNOTATION_COLLECTION)

    autor_counts = value_counts_unique_values(collection_data, "autor")
    print("\nConteo de valores únicos para el campo 'autor':")
    print(autor_counts)

    disconnect_from_mongo(db.client)
