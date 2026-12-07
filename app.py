import json
import os
import sqlite3
from pathlib import Path

import redis
from flask import Flask, current_app, g, jsonify, request


ENTITIES = {
    "products": {
        "table": "products",
        "columns": ("name", "price"),
        "required": ("name", "price"),
    },
    "categories": {
        "table": "categories",
        "columns": ("name", "description"),
        "required": ("name",),
    },
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    price REAL NOT NULL CHECK (price >= 0)
);
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT ''
);
"""


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.getenv("SQLITE_PATH", "/data/app.db"),
        REDIS_HOST=os.getenv("REDIS_HOST", "redis"),
        REDIS_PORT=int(os.getenv("REDIS_PORT", "6379")),
    )
    if test_config:
        app.config.update(test_config)

    app.extensions["cache"] = app.config.get("CACHE") or redis.Redis(
        host=app.config["REDIS_HOST"],
        port=app.config["REDIS_PORT"],
        decode_responses=True,
    )

    database_path = app.config["DATABASE"]
    if database_path != ":memory:":
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database_path) as connection:
        connection.executescript(SCHEMA)

    @app.teardown_appcontext
    def close_database(_error=None):
        connection = g.pop("_database", None)
        if connection is not None:
            connection.close()

    def get_database():
        if "_database" not in g:
            connection = sqlite3.connect(current_app.config["DATABASE"])
            connection.row_factory = sqlite3.Row
            g._database = connection
        return g._database

    def entity_config(name):
        return ENTITIES.get(name)

    def cache_key(entity, item_id=None):
        return f"{entity}:{item_id}" if item_id is not None else f"{entity}:list"

    def invalidate_cache(entity, item_id=None):
        cache = current_app.extensions["cache"]
        keys = [cache_key(entity)]
        if item_id is not None:
            keys.append(cache_key(entity, item_id))
        cache.delete(*keys)

    def validate_payload(entity, payload):
        config = entity_config(entity)
        if not isinstance(payload, dict):
            return None, "A requisição deve conter um objeto JSON."

        values = {}
        for field in config["columns"]:
            value = payload.get(field)
            if field == "description" and value is None:
                value = ""
            if field in config["required"] and value is None:
                return None, f"O campo '{field}' é obrigatório."
            if field == "name" and value is not None:
                if not isinstance(value, str) or not value.strip():
                    return None, "O campo 'name' deve ser um texto não vazio."
                value = value.strip()
            if field == "description" and not isinstance(value, str):
                return None, "O campo 'description' deve ser um texto."
            if field == "price":
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    return None, "O campo 'price' deve ser numérico."
                if value < 0:
                    return None, "O campo 'price' não pode ser negativo."
            values[field] = value
        return values, None

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.get("/api/<entity>")
    def list_entities(entity):
        config = entity_config(entity)
        if config is None:
            return jsonify(error="Entidade não encontrada."), 404

        cache = current_app.extensions["cache"]
        key = cache_key(entity)
        cached = cache.get(key)
        if cached is not None:
            return jsonify(json.loads(cached))

        rows = get_database().execute(
            f"SELECT * FROM {config['table']} ORDER BY id"
        ).fetchall()
        results = [dict(row) for row in rows]
        cache.setex(key, 300, json.dumps(results))
        return jsonify(results)

    @app.get("/api/<entity>/<int:item_id>")
    def get_entity(entity, item_id):
        config = entity_config(entity)
        if config is None:
            return jsonify(error="Entidade não encontrada."), 404

        cache = current_app.extensions["cache"]
        key = cache_key(entity, item_id)
        cached = cache.get(key)
        if cached is not None:
            return jsonify(json.loads(cached))

        row = get_database().execute(
            f"SELECT * FROM {config['table']} WHERE id = ?", (item_id,)
        ).fetchone()
        if row is None:
            return jsonify(error="Registro não encontrado."), 404

        result = dict(row)
        cache.setex(key, 300, json.dumps(result))
        return jsonify(result)

    @app.post("/api/<entity>")
    def create_entity(entity):
        config = entity_config(entity)
        if config is None:
            return jsonify(error="Entidade não encontrada."), 404
        if not request.is_json:
            return jsonify(error="Envie o corpo como application/json."), 400

        values, error = validate_payload(entity, request.get_json())
        if error:
            return jsonify(error=error), 400

        fields = config["columns"]
        placeholders = ", ".join("?" for _ in fields)
        cursor = get_database().execute(
            f"INSERT INTO {config['table']} "
            f"({', '.join(fields)}) VALUES ({placeholders})",
            tuple(values[field] for field in fields),
        )
        get_database().commit()
        invalidate_cache(entity)
        result = {"id": cursor.lastrowid, **values}
        return jsonify(result), 201

    @app.put("/api/<entity>/<int:item_id>")
    def update_entity(entity, item_id):
        config = entity_config(entity)
        if config is None:
            return jsonify(error="Entidade não encontrada."), 404
        if not request.is_json:
            return jsonify(error="Envie o corpo como application/json."), 400

        values, error = validate_payload(entity, request.get_json())
        if error:
            return jsonify(error=error), 400

        fields = config["columns"]
        assignments = ", ".join(f"{field} = ?" for field in fields)
        cursor = get_database().execute(
            f"UPDATE {config['table']} SET {assignments} WHERE id = ?",
            (*[values[field] for field in fields], item_id),
        )
        if cursor.rowcount == 0:
            get_database().rollback()
            return jsonify(error="Registro não encontrado."), 404
        get_database().commit()
        invalidate_cache(entity, item_id)
        return jsonify({"id": item_id, **values})

    @app.delete("/api/<entity>/<int:item_id>")
    def delete_entity(entity, item_id):
        config = entity_config(entity)
        if config is None:
            return jsonify(error="Entidade não encontrada."), 404

        cursor = get_database().execute(
            f"DELETE FROM {config['table']} WHERE id = ?", (item_id,)
        )
        if cursor.rowcount == 0:
            get_database().rollback()
            return jsonify(error="Registro não encontrado."), 404
        get_database().commit()
        invalidate_cache(entity, item_id)
        return "", 204

    return app


app = create_app()
