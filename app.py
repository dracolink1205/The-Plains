import os
import sqlite3
import secrets
from datetime import datetime, timezone
import math
import json
import sys
import shutil
import io
import zipfile
import re
import unicodedata
import yaml

from flask import Flask, render_template, jsonify, request, send_file, send_from_directory, abort

RESOURCE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
if getattr(sys, "frozen", False):
    DATA_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    DATA_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(
    __name__,
    template_folder=os.path.join(RESOURCE_DIR, "templates"),
    static_folder=os.path.join(RESOURCE_DIR, "static"),
)

                                                                              
                                
                                                                              

_legacy_texture_index = None

def _texture_key(value):
    normalized = unicodedata.normalize('NFKD', str(value)).encode('ascii', 'ignore').decode('ascii')
    return normalized.casefold()

def _get_legacy_texture_index():
    global _legacy_texture_index
    if _legacy_texture_index is None:
        index = {}
        texture_root = os.path.realpath(os.path.join(RESOURCE_DIR, 'static', 'assets', 'textures'))
        for current, _, names in os.walk(texture_root):
            for name in names:
                if not name.lower().endswith(('.png', '.jpg', '.jpeg', '.webp', '.gif')):
                    continue
                full = os.path.realpath(os.path.join(current, name))
                if full.startswith(texture_root + os.sep):
                    index.setdefault(_texture_key(name), []).append(full)
        _legacy_texture_index = index
    return _legacy_texture_index

@app.route('/static/textures/<path:legacy_path>')
def legacy_texture(legacy_path):
    if not legacy_path or '\\' in legacy_path or any(part in ('', '.', '..') for part in legacy_path.split('/')):
        abort(400)
    legacy_name = os.path.basename(legacy_path)
    aliases = {'hign_grass_up.png': 'high_grass_up.png', 'cooper_block.png': 'raw_cooper_block.png'}
    lookup_name = aliases.get(legacy_name.lower(), legacy_name)
    candidates = _get_legacy_texture_index().get(_texture_key(lookup_name), [])
    if not candidates:
        abort(404)
    if len(candidates) > 1:
        wanted = [_texture_key(part) for part in legacy_path.split('/')[:-1]]
        scored = []
        for candidate in candidates:
            relative = _texture_key(os.path.relpath(candidate, os.path.join(RESOURCE_DIR, 'static', 'assets', 'textures')).replace('\\', '/'))
            score = sum(1 for part in wanted if part and part in relative)
            scored.append((score, candidate))
        scored.sort(reverse=True)
        if len(scored) > 1 and scored[0][0] == scored[1][0]:
            abort(404)
        target = scored[0][1]
    else:
        target = candidates[0]
    return send_file(target, conditional=True, max_age=86400)

@app.route("/favicon.ico")
@app.route("/static/favicon.ico")
def favicon():
    return send_from_directory(os.path.join(app.static_folder, 'assets', 'favicons'), "favicon.ico", mimetype="image/vnd.microsoft.icon")


BASE_DIR = DATA_DIR
DATABASE = os.path.join(DATA_DIR, "worlds.db")
_legacy_database = os.path.join(RESOURCE_DIR, "worlds.db")
if not os.path.exists(DATABASE) and os.path.isfile(_legacy_database) and os.path.abspath(_legacy_database) != os.path.abspath(DATABASE):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        shutil.copy2(_legacy_database, DATABASE)
    except OSError:
        pass




ASSET_PACK_DIRS = [
    os.path.join(DATA_DIR, "extras", "asset_packs"),
    os.path.join(DATA_DIR, "asset_packs"),
    os.path.join(RESOURCE_DIR, "extras", "asset_packs"),
    os.path.join(DATA_DIR, "texture_packs"),  # compatibilité avec les anciens packs
    os.path.join(RESOURCE_DIR, "static", "texture_packs"),
]
TEXTURE_PACK_DIRS = ASSET_PACK_DIRS
os.makedirs(os.path.join(DATA_DIR, "asset_packs"), exist_ok=True)
MOD_DIRS = [
    os.path.join(DATA_DIR, "extras", "mods"),
    os.path.join(DATA_DIR, "mods"),  # compatibilité avec les installations précédentes
    os.path.join(RESOURCE_DIR, "extras", "mods"),
    os.path.join(RESOURCE_DIR, "static", "mods"),  # compatibilité historique
]
os.makedirs(os.path.join(DATA_DIR, "extras", "mods"), exist_ok=True)
os.makedirs(os.path.join(DATA_DIR, "extras", "asset_packs"), exist_ok=True)
os.makedirs(os.path.join(DATA_DIR, "extras", "shaders"), exist_ok=True)
os.makedirs(os.path.join(DATA_DIR, "asset_packs"), exist_ok=True)
SHADER_DIRS = [
    os.path.join(DATA_DIR, "extras", "shaders"),
    os.path.join(DATA_DIR, "shaders"),
    os.path.join(RESOURCE_DIR, "static", "shaders"),
]

def _safe_id(value):
    """Valide un identifiant de pack/mod avant tout accès au système de fichiers."""
    return bool(value and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value))

def _read_pack_manifest_bytes(raw, fallback_id):
    """Lit pack.yml (prioritaire) ou manifest.json, sans tags YAML exécutables."""
    try:
        text = raw.decode("utf-8-sig")
        try:
            data = json.loads(text)
        except ValueError:
            data = yaml.safe_load(text)
        if not isinstance(data, dict):
            return None
        # Accepte aussi les variantes snake_case pour faciliter la migration.
        if "pack-type" not in data and "pack_type" in data:
            data["pack-type"] = data["pack_type"]
        data.setdefault("pack-type", "texture")
        data.setdefault("id", fallback_id)
        data.setdefault("name", fallback_id)
        data.setdefault("description", "")
        data.setdefault("version", "1.0.0")
        return data
    except (UnicodeError, ValueError, TypeError, yaml.YAMLError):
        return None

def _manifest_from_folder(folder, fallback_id):
    for filename in ("pack.yml", "pack.yaml", "manifest.json"):
        manifest_path = os.path.join(folder, filename)
        try:
            with open(manifest_path, "rb") as stream:
                return _read_pack_manifest_bytes(stream.read(1024 * 1024 + 1), fallback_id)
        except OSError:
            continue
    return None


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db():
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db():
    db = get_db()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS worlds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            seed TEXT NOT NULL,
            created_at TEXT NOT NULL,
            last_played_at TEXT NOT NULL,
            options_json TEXT NOT NULL DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS block_changes (
            world_id INTEGER NOT NULL,
            dimension TEXT NOT NULL,
            x INTEGER NOT NULL,
            y INTEGER NOT NULL,
            z INTEGER NOT NULL,
            block_id INTEGER NOT NULL,
            PRIMARY KEY (world_id, dimension, x, y, z),
            FOREIGN KEY (world_id) REFERENCES worlds(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS player_state (
            world_id INTEGER NOT NULL,
            dimension TEXT NOT NULL,
            x REAL NOT NULL,
            y REAL NOT NULL,
            z REAL NOT NULL,
            rot_x REAL NOT NULL DEFAULT 0,
            rot_y REAL NOT NULL DEFAULT 0,
            health REAL NOT NULL DEFAULT 9,
            selected_slot INTEGER NOT NULL DEFAULT 0,
            camera_mode INTEGER NOT NULL DEFAULT 0,
            velocity_x REAL NOT NULL DEFAULT 0,
            velocity_y REAL NOT NULL DEFAULT 0,
            velocity_z REAL NOT NULL DEFAULT 0,
            inventory_json TEXT NOT NULL DEFAULT '[]',
            armor_json TEXT NOT NULL DEFAULT '{}',
            PRIMARY KEY (world_id, dimension),
            FOREIGN KEY (world_id) REFERENCES worlds(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS world_state (
            world_id INTEGER PRIMARY KEY,
            current_dimension TEXT NOT NULL DEFAULT 'overworld',
            day_time REAL NOT NULL DEFAULT 48,
            generation_version INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (world_id) REFERENCES worlds(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS block_data (
            world_id INTEGER NOT NULL,
            dimension TEXT NOT NULL,
            x INTEGER NOT NULL,
            y INTEGER NOT NULL,
            z INTEGER NOT NULL,
            data_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (world_id, dimension, x, y, z),
            FOREIGN KEY (world_id) REFERENCES worlds(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS generated_chunks (
            world_id INTEGER NOT NULL,
            dimension TEXT NOT NULL,
            chunk_x INTEGER NOT NULL,
            chunk_z INTEGER NOT NULL,
            generation_version INTEGER NOT NULL DEFAULT 1,
            generated_at TEXT NOT NULL,
            PRIMARY KEY (world_id, dimension, chunk_x, chunk_z),
            FOREIGN KEY (world_id) REFERENCES worlds(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_block_changes_world_dimension
            ON block_changes(world_id, dimension);

        CREATE INDEX IF NOT EXISTS idx_player_state_world
            ON player_state(world_id);

        CREATE INDEX IF NOT EXISTS idx_generated_chunks_world_dimension
            ON generated_chunks(world_id, dimension);
    """)
                                                                          
                                                
    world_columns = {row[1] for row in db.execute("PRAGMA table_info(worlds)").fetchall()}
    if "options_json" not in world_columns:
        db.execute("ALTER TABLE worlds ADD COLUMN options_json TEXT NOT NULL DEFAULT '{}'")

    existing = {row[1] for row in db.execute("PRAGMA table_info(player_state)").fetchall()}
    migrations = {
        "health": "REAL NOT NULL DEFAULT 9",
        "selected_slot": "INTEGER NOT NULL DEFAULT 0",
        "camera_mode": "INTEGER NOT NULL DEFAULT 0",
        "velocity_x": "REAL NOT NULL DEFAULT 0",
        "velocity_y": "REAL NOT NULL DEFAULT 0",
        "velocity_z": "REAL NOT NULL DEFAULT 0",
        "inventory_json": "TEXT NOT NULL DEFAULT '[]'",
        "armor_json": "TEXT NOT NULL DEFAULT '{}'",
    }
    for column, definition in migrations.items():
        if column not in existing:
            db.execute(f"ALTER TABLE player_state ADD COLUMN {column} {definition}")

    player_columns = {row['name'] for row in db.execute('PRAGMA table_info(player_state)').fetchall()}
    if 'hunger' not in player_columns:
        db.execute('ALTER TABLE player_state ADD COLUMN hunger REAL NOT NULL DEFAULT 20')
    if 'saturation' not in player_columns:
        db.execute('ALTER TABLE player_state ADD COLUMN saturation REAL NOT NULL DEFAULT 5')
    db.commit()
    db.close()


                                                          
init_db()


def world_to_dict(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "seed": row["seed"],
        "created_at": row["created_at"],
        "last_played_at": row["last_played_at"],
        "options": json.loads(row["options_json"] or "{}") if "options_json" in row.keys() else {},
    }


def get_world_or_404(db, world_id):
    row = db.execute(
        "SELECT * FROM worlds WHERE id = ?",
        (world_id,)
    ).fetchone()

    if row is None:
        return None

    return row


                                                                              
       
                                                                              

@app.route('/')
def menu():
    return render_template('menu.html')


@app.route('/game')
def game():
    return render_template('index.html')


                                                                              
              
                                                                              

@app.route('/api/worlds', methods=['GET'])
def list_worlds():
    db = get_db()

    rows = db.execute("""
        SELECT *
        FROM worlds
        ORDER BY last_played_at DESC, id DESC
    """).fetchall()

    db.close()

    return jsonify({
        "worlds": [world_to_dict(row) for row in rows]
    })


@app.route('/api/worlds', methods=['POST'])
def create_world():
    data = request.get_json(silent=True) or {}

    name = str(data.get("name", "")).strip()
    raw_seed = data.get("seed", "")
    seed = "" if raw_seed is None else str(raw_seed).strip()

    if not name:
        return jsonify({
            "error": "Le nom du monde est obligatoire."
        }), 400

    if len(name) > 64:
        return jsonify({
            "error": "Le nom du monde est trop long (64 caractères maximum)."
        }), 400

                                                    
    if not seed:
        seed = str(secrets.randbits(32))

    if len(seed) > 128:
        return jsonify({
            "error": "La seed est trop longue (128 caractères maximum)."
        }), 400

    options = data.get("options", {})
    if not isinstance(options, dict) or len(options) > 100:
        return jsonify({"error": "Options de monde invalides."}), 400
    try:
        options_json = json.dumps(options, ensure_ascii=False)
        if len(options_json.encode("utf-8")) > 32768:
            return jsonify({"error": "Les options de monde dépassent la taille autorisée."}), 400
    except (TypeError, ValueError):
        return jsonify({"error": "Options de monde invalides."}), 400

    now = utc_now()

    db = get_db()
    cursor = db.execute("""
        INSERT INTO worlds (name, seed, created_at, last_played_at, options_json)
        VALUES (?, ?, ?, ?, ?)
    """, (name, seed, now, now, options_json))

    world_id = cursor.lastrowid
    db.execute("""
        INSERT INTO world_state (world_id, current_dimension, day_time, generation_version, updated_at)
        VALUES (?, 'overworld', 48, 3, ?)
    """, (world_id, now))
    db.commit()

    row = db.execute(
        "SELECT * FROM worlds WHERE id = ?",
        (world_id,)
    ).fetchone()

    db.close()

    return jsonify({
        "world": world_to_dict(row)
    }), 201


@app.route('/api/worlds/<int:world_id>', methods=['GET'])
def get_world(world_id):
    db = get_db()
    row = get_world_or_404(db, world_id)

    if row is None:
        db.close()
        return jsonify({"error": "Monde introuvable."}), 404

                                                                
    now = utc_now()
    db.execute(
        "UPDATE worlds SET last_played_at = ? WHERE id = ?",
        (now, world_id)
    )
    db.commit()

    row = db.execute(
        "SELECT * FROM worlds WHERE id = ?",
        (world_id,)
    ).fetchone()

    db.close()

    return jsonify({
        "world": world_to_dict(row)
    })


@app.route('/api/worlds/<int:world_id>', methods=['DELETE'])
def delete_world(world_id):
    db = get_db()

    row = get_world_or_404(db, world_id)
    if row is None:
        db.close()
        return jsonify({"error": "Monde introuvable."}), 404

    db.execute(
        "DELETE FROM worlds WHERE id = ?",
        (world_id,)
    )
    db.commit()
    db.close()

    return jsonify({
        "ok": True,
        "deleted": world_id
    })


                                                                              
                      
 
             
                                       
                                                                    
                                            
                                                                              

@app.route('/api/worlds/<int:world_id>/changes', methods=['GET'])
def get_block_changes(world_id):
    dimension = str(request.args.get("dimension", "")).strip()

    db = get_db()

    if get_world_or_404(db, world_id) is None:
        db.close()
        return jsonify({"error": "Monde introuvable."}), 404

    if dimension:
        rows = db.execute("""
            SELECT dimension, x, y, z, block_id
            FROM block_changes
            WHERE world_id = ? AND dimension = ?
        """, (world_id, dimension)).fetchall()
    else:
        rows = db.execute("""
            SELECT dimension, x, y, z, block_id
            FROM block_changes
            WHERE world_id = ?
        """, (world_id,)).fetchall()

    db.close()

    return jsonify({
        "changes": [
            {
                "dimension": row["dimension"],
                "x": row["x"],
                "y": row["y"],
                "z": row["z"],
                "block_id": row["block_id"],
            }
            for row in rows
        ]
    })


@app.route('/api/worlds/<int:world_id>/changes', methods=['POST'])
def save_block_changes(world_id):
    data = request.get_json(silent=True) or {}
    changes = data.get("changes")

    if not isinstance(changes, list):
        return jsonify({
            "error": "Le champ 'changes' doit être une liste."
        }), 400

    if len(changes) > 5000:
        return jsonify({
            "error": "Trop de modifications dans une seule requête (5000 maximum)."
        }), 400

    db = get_db()

    if get_world_or_404(db, world_id) is None:
        db.close()
        return jsonify({"error": "Monde introuvable."}), 404

    try:
        for change in changes:
            if not isinstance(change, dict):
                raise ValueError("Modification invalide.")

            dimension = str(change.get("dimension", "")).strip()
            x = int(change["x"])
            y = int(change["y"])
            z = int(change["z"])
            block_id = int(change["block_id"])

            if not dimension:
                raise ValueError("Dimension manquante.")

            if len(dimension) > 64:
                raise ValueError("Nom de dimension trop long.")

            if y < 0 or y >= 128:
                raise ValueError("Coordonnée Y hors limites.")

            if block_id < 0 or block_id > 255:
                raise ValueError("ID de bloc invalide.")

            db.execute("""
                INSERT INTO block_changes (
                    world_id, dimension, x, y, z, block_id
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(world_id, dimension, x, y, z)
                DO UPDATE SET block_id = excluded.block_id
            """, (
                world_id,
                dimension,
                x,
                y,
                z,
                block_id
            ))

        db.commit()

    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.rollback()
        db.close()
        return jsonify({
            "error": str(exc)
        }), 400

    db.close()

    return jsonify({
        "ok": True,
        "saved": len(changes)
    })


                                                                              
                                       
                                                                              

@app.route('/api/worlds/<int:world_id>/state', methods=['GET'])
def get_world_state(world_id):
    db = get_db()
    if get_world_or_404(db, world_id) is None:
        db.close()
        return jsonify({"error": "Monde introuvable."}), 404

    row = db.execute("SELECT * FROM world_state WHERE world_id = ?", (world_id,)).fetchone()
    if row is None:
        now = utc_now()
        db.execute("""
            INSERT INTO world_state (world_id, current_dimension, day_time, generation_version, updated_at)
            VALUES (?, 'overworld', 48, 3, ?)
        """, (world_id, now))
        db.commit()
        row = db.execute("SELECT * FROM world_state WHERE world_id = ?", (world_id,)).fetchone()

    db.close()
    return jsonify({
        "state": {
            "current_dimension": row["current_dimension"],
            "day_time": row["day_time"],
            "generation_version": row["generation_version"],
            "updated_at": row["updated_at"],
        }
    })


@app.route('/api/worlds/<int:world_id>/state', methods=['PUT'])
def save_world_state(world_id):
    data = request.get_json(silent=True) or {}
    dimension = str(data.get("current_dimension", "overworld")).strip()
    try:
        day_time = float(data.get("day_time", 48))
        generation_version = int(data.get("generation_version", 1))
    except (TypeError, ValueError):
        return jsonify({"error": "État du monde invalide."}), 400

    if not dimension or len(dimension) > 64 or not math.isfinite(day_time) or generation_version < 1:
        return jsonify({"error": "État du monde invalide."}), 400

    db = get_db()
    if get_world_or_404(db, world_id) is None:
        db.close()
        return jsonify({"error": "Monde introuvable."}), 404

    now = utc_now()
    db.execute("""
        INSERT INTO world_state (world_id, current_dimension, day_time, generation_version, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(world_id) DO UPDATE SET
            current_dimension = excluded.current_dimension,
            day_time = excluded.day_time,
            generation_version = excluded.generation_version,
            updated_at = excluded.updated_at
    """, (world_id, dimension, day_time, generation_version, now))
    db.execute("UPDATE worlds SET last_played_at = ? WHERE id = ?", (now, world_id))
    db.commit()
    db.close()
    return jsonify({"ok": True})


@app.route('/api/worlds/<int:world_id>/generated-chunks', methods=['GET'])
def get_generated_chunks(world_id):
    dimension = str(request.args.get("dimension", "")).strip()
    db = get_db()
    if get_world_or_404(db, world_id) is None:
        db.close()
        return jsonify({"error": "Monde introuvable."}), 404

    if dimension:
        rows = db.execute("""
            SELECT dimension, chunk_x, chunk_z, generation_version
            FROM generated_chunks
            WHERE world_id = ? AND dimension = ?
        """, (world_id, dimension)).fetchall()
    else:
        rows = db.execute("""
            SELECT dimension, chunk_x, chunk_z, generation_version
            FROM generated_chunks
            WHERE world_id = ?
        """, (world_id,)).fetchall()
    db.close()

    return jsonify({"chunks": [{
        "dimension": row["dimension"],
        "chunk_x": row["chunk_x"],
        "chunk_z": row["chunk_z"],
        "generation_version": row["generation_version"],
    } for row in rows]})


@app.route('/api/worlds/<int:world_id>/generated-chunks', methods=['POST'])
def save_generated_chunks(world_id):
    data = request.get_json(silent=True) or {}
    chunks = data.get("chunks")
    if not isinstance(chunks, list):
        return jsonify({"error": "Le champ 'chunks' doit être une liste."}), 400
    if len(chunks) > 5000:
        return jsonify({"error": "Trop de chunks dans une seule requête (5000 maximum)."}), 400

    db = get_db()
    if get_world_or_404(db, world_id) is None:
        db.close()
        return jsonify({"error": "Monde introuvable."}), 404

    try:
        now = utc_now()
        for chunk in chunks:
            if not isinstance(chunk, dict):
                raise ValueError("Chunk invalide.")
            dimension = str(chunk.get("dimension", "")).strip()
            cx = int(chunk["chunk_x"])
            cz = int(chunk["chunk_z"])
            generation_version = int(chunk.get("generation_version", 1))
            if not dimension or len(dimension) > 64 or generation_version < 1:
                raise ValueError("Métadonnées de chunk invalides.")
            db.execute("""
                INSERT INTO generated_chunks (world_id, dimension, chunk_x, chunk_z, generation_version, generated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(world_id, dimension, chunk_x, chunk_z)
                DO UPDATE SET generation_version = excluded.generation_version
            """, (world_id, dimension, cx, cz, generation_version, now))
        db.commit()
    except (KeyError, TypeError, ValueError, OverflowError):
        db.rollback()
        db.close()
        return jsonify({"error": "Métadonnées de chunk invalides."}), 400

    db.close()
    return jsonify({"ok": True, "saved": len(chunks)})


                                                                              
                          
                                                                              

@app.route('/api/worlds/<int:world_id>/player', methods=['GET'])
def get_player_state(world_id):
    dimension = str(request.args.get("dimension", "")).strip()
    db = get_db()
    if get_world_or_404(db, world_id) is None:
        db.close()
        return jsonify({"error": "Monde introuvable."}), 404

    query = """
        SELECT dimension, x, y, z, rot_x, rot_y, health, hunger, saturation, selected_slot, camera_mode,
               velocity_x, velocity_y, velocity_z, inventory_json, armor_json
        FROM player_state
        WHERE world_id = ?
    """
    params = [world_id]
    if dimension:
        query += " AND dimension = ?"
        params.append(dimension)
    rows = db.execute(query, params).fetchall()
    db.close()

    def row_to_state(row):
        try:
            inventory = json.loads(row["inventory_json"] or "[]")
        except (TypeError, ValueError):
            inventory = []
        try:
            armor = json.loads(row["armor_json"] or "{}")
        except (TypeError, ValueError):
            armor = {}
        return {
            "dimension": row["dimension"],
            "x": row["x"], "y": row["y"], "z": row["z"],
            "rot_x": row["rot_x"], "rot_y": row["rot_y"],
            "health": row["health"],
            "hunger": row["hunger"],
            "saturation": row["saturation"],
            "selected_slot": row["selected_slot"],
            "camera_mode": row["camera_mode"],
            "velocity_x": row["velocity_x"], "velocity_y": row["velocity_y"], "velocity_z": row["velocity_z"],
            "inventory": inventory,
            "armor": armor if isinstance(armor, dict) else {},
        }

    if dimension:
        return jsonify({"state": row_to_state(rows[0]) if rows else None})
    return jsonify({"states": [row_to_state(row) for row in rows]})


@app.route('/api/worlds/<int:world_id>/player', methods=['PUT'])
def save_player_state(world_id):
    data = request.get_json(silent=True) or {}
    dimension = str(data.get("dimension", "")).strip()
    if not dimension or len(dimension) > 64:
        return jsonify({"error": "Dimension manquante ou invalide."}), 400

    try:
        values = {
            "x": float(data["x"]), "y": float(data["y"]), "z": float(data["z"]),
            "rot_x": float(data.get("rot_x", 0)), "rot_y": float(data.get("rot_y", 0)),
            "health": float(data.get("health", 9)),
            "hunger": float(data.get("hunger", 20)),
            "saturation": float(data.get("saturation", 5)),
            "selected_slot": int(data.get("selected_slot", 0)),
            "camera_mode": int(data.get("camera_mode", 0)),
            "velocity_x": float(data.get("velocity_x", 0)),
            "velocity_y": float(data.get("velocity_y", 0)),
            "velocity_z": float(data.get("velocity_z", 0)),
        }
        inventory = data.get("inventory", [])
        if not isinstance(inventory, list) or len(inventory) != 36:
            raise ValueError("Inventaire invalide.")
        if not all(math.isfinite(values[key]) for key in ("x", "y", "z", "rot_x", "rot_y", "health", "hunger", "saturation", "velocity_x", "velocity_y", "velocity_z")):
            raise ValueError("Valeurs numériques non finies.")
        if values["health"] < 0 or values["health"] > 10 or values["hunger"] < 0 or values["hunger"] > 20 or values["saturation"] < 0 or values["saturation"] > values["hunger"] or values["selected_slot"] < 0 or values["selected_slot"] > 8:
            raise ValueError("Vie, faim, saturation ou emplacement sélectionné invalide.")
        for slot in inventory:
            if not isinstance(slot, dict): raise ValueError("Objet d’inventaire invalide.")
            item_id, count = int(slot.get("type", 0)), int(slot.get("count", 0))
            if item_id < 0 or item_id > 9007199254740991 or count < 0 or count > 100:
                raise ValueError("Pile d’inventaire invalide.")
        inventory_json = json.dumps(inventory, separators=(",", ":"))
        armor = data.get("armor", {})
        if not isinstance(armor, dict) or any(slot not in ("head", "chest", "legs", "feet") for slot in armor):
            raise ValueError("Équipement invalide.")
        for slot, item in armor.items():
            if not isinstance(item, dict) or int(item.get("type", 0)) < 0 or int(item.get("count", 0)) not in (0, 1):
                raise ValueError("Équipement invalide.")
        armor_json = json.dumps(armor, separators=(",", ":"))
    except (KeyError, TypeError, ValueError, OverflowError):
        return jsonify({"error": "État du joueur invalide."}), 400

    db = get_db()
    if get_world_or_404(db, world_id) is None:
        db.close()
        return jsonify({"error": "Monde introuvable."}), 404

    db.execute("""
        INSERT INTO player_state (
            world_id, dimension, x, y, z, rot_x, rot_y, health, hunger, saturation, selected_slot,
            camera_mode, velocity_x, velocity_y, velocity_z, inventory_json, armor_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(world_id, dimension) DO UPDATE SET
            x = excluded.x, y = excluded.y, z = excluded.z,
            rot_x = excluded.rot_x, rot_y = excluded.rot_y,
            health = excluded.health, hunger = excluded.hunger, saturation = excluded.saturation, selected_slot = excluded.selected_slot,
            camera_mode = excluded.camera_mode,
            velocity_x = excluded.velocity_x, velocity_y = excluded.velocity_y, velocity_z = excluded.velocity_z,
            inventory_json = excluded.inventory_json,
            armor_json = excluded.armor_json
    """, (world_id, dimension, values["x"], values["y"], values["z"], values["rot_x"], values["rot_y"],
          values["health"], values["hunger"], values["saturation"], values["selected_slot"], values["camera_mode"], values["velocity_x"],
          values["velocity_y"], values["velocity_z"], inventory_json, armor_json))
    db.execute("UPDATE worlds SET last_played_at = ? WHERE id = ?", (utc_now(), world_id))
    db.commit()
    db.close()
    return jsonify({"ok": True})


                                                                              
                                        
                                                                              




_LEGACY_TEXTURE_INDEX = None
def _texture_key(value):
    value = unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode('ascii').lower()
    return value

def _get_legacy_texture_index():
    global _LEGACY_TEXTURE_INDEX
    if _LEGACY_TEXTURE_INDEX is None:
        index = {}
        texture_root = os.path.join(app.static_folder, 'assets', 'textures')
        for current, _dirs, files in os.walk(texture_root):
            for name in files:
                index.setdefault(_texture_key(name), []).append(os.path.join(current, name))
        _LEGACY_TEXTURE_INDEX = index
    return _LEGACY_TEXTURE_INDEX

@app.route('/static/textures/<path:filename>')
def legacy_texture_path(filename):
    """Résout les anciens chemins vers la nouvelle arborescence d’assets."""
    root = os.path.join(app.static_folder, 'assets', 'textures')
    direct = os.path.realpath(os.path.join(root, filename))
    if direct.startswith(os.path.realpath(root) + os.sep) and os.path.isfile(direct):
        return send_file(direct, mimetype=__import__('mimetypes').guess_type(direct)[0], max_age=0)
    aliases = {
        'wooden_axe.png': 'items/tools/stone/stone_axe.png',
        'wooden_pick.png': 'items/tools/stone/stone_pick.png',
        'wooden_shovel.png': 'items/tools/stone/stone_shovel.png',
        'wooden_sword.png': 'items/tools/stone/stone_sword.png',
        'cooper_block.png': 'blocks/undergrounds/ore-blocks/raw_cooper_block.png',
        'hign_grass_up.png': 'blocks/naturals/grass/high_grass_up.png',
        'portal.png': 'blocks/undergrounds/others/obsidian.png',
        'portal_cadre.png': 'blocks/undergrounds/others/obsidian.png',
    }
    alias = aliases.get(os.path.basename(filename).lower())
    if alias:
        alias_path = os.path.realpath(os.path.join(root, alias))
        if alias_path.startswith(os.path.realpath(root) + os.sep) and os.path.isfile(alias_path):
            return send_file(alias_path, mimetype=__import__('mimetypes').guess_type(alias_path)[0], max_age=0)
    candidates = _get_legacy_texture_index().get(_texture_key(os.path.basename(filename)), [])
    if not candidates:
        abort(404)
    requested_parts = set(_texture_key(filename).replace('\\', '/').split('/'))
    def score(path):
        parts = set(_texture_key(os.path.relpath(path, root)).split(os.sep))
        return len(requested_parts & parts)
    chosen = max(candidates, key=score)
    return send_file(chosen, mimetype=__import__('mimetypes').guess_type(chosen)[0], max_age=0)

_LEGACY_SOUND_INDEX = None
@app.route('/static/sounds/<path:filename>')
def legacy_sound_path(filename):
    """Résout les anciens chemins sonores vers la nouvelle arborescence."""
    global _LEGACY_SOUND_INDEX
    sound_root = os.path.join(app.static_folder, 'assets', 'sounds')
    direct = os.path.realpath(os.path.join(sound_root, filename))
    if direct.startswith(os.path.realpath(sound_root) + os.sep) and os.path.isfile(direct):
        return send_file(direct, mimetype=__import__('mimetypes').guess_type(direct)[0], max_age=0)
    if _LEGACY_SOUND_INDEX is None:
        _LEGACY_SOUND_INDEX = {}
        for current, _dirs, files in os.walk(sound_root):
            for name in files: _LEGACY_SOUND_INDEX.setdefault(name.lower(), []).append(os.path.join(current, name))
    candidates = _LEGACY_SOUND_INDEX.get(os.path.basename(filename).lower(), [])
    if not candidates: abort(404)
    return send_file(candidates[0], mimetype=__import__('mimetypes').guess_type(candidates[0])[0], max_age=0)

@app.route('/api/block-ui/<path:ui_path>')
def get_block_ui(ui_path):
    if not isinstance(ui_path, str) or ui_path.startswith('/') or '\\' in ui_path or any(part in ('.', '..', '') for part in ui_path.split('/')):
        abort(400)
    if not ui_path.lower().endswith('.html'):
        abort(400)
    base = os.path.realpath(os.path.join(RESOURCE_DIR, 'templates', 'in-game-UI'))
    target = os.path.realpath(os.path.join(base, ui_path))
    if not target.startswith(base + os.sep) or not os.path.isfile(target):
        abort(404)
    return send_file(target, mimetype='text/html', max_age=0)

@app.route('/api/texture-packs')
@app.route('/api/asset-packs')
def list_texture_packs():
    """Expose les packs installés sans extraire leurs archives ZIP."""
    packs = [{"id": "default", "name": "Assets de La Plaine", "description": "Ressources originales du jeu", "version": "base", "built_in": True}]
    seen = {"default"}
    for root in TEXTURE_PACK_DIRS:
        if not os.path.isdir(root):
            continue
        for entry in sorted(os.listdir(root)):
            path = os.path.join(root, entry)
            if os.path.isfile(path) and not entry.lower().endswith('.zip'):
                continue
            pack_id = os.path.splitext(entry)[0] if entry.lower().endswith('.zip') else entry
            if not _safe_id(pack_id) or pack_id in seen:
                continue
            manifest = None
            if os.path.isfile(path) and entry.lower().endswith('.zip'):
                try:
                    with zipfile.ZipFile(path) as archive:
                        names = set(archive.namelist())
                        manifest_name = next((n for n in ('pack.yml', 'pack.yaml', 'manifest.json', 'asset_pack/manifest.json', 'texture_pack/manifest.json') if n in names), None)
                        if manifest_name:
                            manifest_info = archive.getinfo(manifest_name)
                            if manifest_info.file_size > 1024 * 1024:
                                continue
                            manifest = _read_pack_manifest_bytes(archive.read(manifest_name), pack_id)
                except (OSError, zipfile.BadZipFile, ValueError, KeyError):
                    continue
            elif os.path.isdir(path):
                manifest = _manifest_from_folder(path, pack_id)
            if not isinstance(manifest, dict):
                manifest = {"id": pack_id, "name": pack_id, "description": "Pack sans manifeste", "version": "?"}
            if not _safe_id(str(manifest.get('id', pack_id))):
                continue
            manifest.update({"id": pack_id, "built_in": False})
            packs.append({k: manifest.get(k) for k in ("id", "name", "description", "version", "built_in", "pack-type")})
            seen.add(pack_id)
    return jsonify({"packs": packs})


@app.route('/api/texture-packs/<pack_id>/manifest')
@app.route('/api/asset-packs/<pack_id>/manifest')
def get_texture_pack_manifest(pack_id):
    """Renvoie le manifeste d'un pack, utilisé pour résoudre les textures en atlas."""
    if not _safe_id(pack_id) or pack_id == 'default':
        abort(404)
    for root in TEXTURE_PACK_DIRS:
        zip_path = os.path.join(root, pack_id + '.zip')
        folder_path = os.path.join(root, pack_id)
        if os.path.isfile(zip_path):
            try:
                with zipfile.ZipFile(zip_path) as archive:
                    names = set(archive.namelist())
                    manifest_name = next((n for n in ('pack.yml', 'pack.yaml', 'manifest.json', 'asset_pack/manifest.json', 'texture_pack/manifest.json') if n in names), None)
                    if manifest_name:
                        info = archive.getinfo(manifest_name)
                        if info.file_size > 1024 * 1024:
                            abort(413)
                        data = _read_pack_manifest_bytes(archive.read(manifest_name), pack_id)
                        if isinstance(data, dict):
                            return jsonify(data)
            except (OSError, zipfile.BadZipFile, ValueError, KeyError):
                continue
        elif os.path.isdir(folder_path):
            data = _manifest_from_folder(folder_path, pack_id)
            if isinstance(data, dict):
                return jsonify(data)
    abort(404)

@app.route('/api/skins')
def list_available_skins():
    """Catalogue les skins natifs et ceux des packs de type skin/all."""
    skins = [{"id": "base:Paul.png", "name": "Paul", "source": "base", "url": "/static/assets/textures/player/skins/Paul.png"}]
    for root in ASSET_PACK_DIRS:
        if not os.path.isdir(root):
            continue
        for entry in sorted(os.listdir(root)):
            pack_id = os.path.splitext(entry)[0] if entry.lower().endswith('.zip') else entry
            if not _safe_id(pack_id):
                continue
            folder = os.path.join(root, entry)
            manifest = None
            files = []
            try:
                if os.path.isfile(folder) and entry.lower().endswith('.zip'):
                    with zipfile.ZipFile(folder) as archive:
                        names = archive.namelist()
                        mname = next((n for n in ('pack.yml','pack.yaml','manifest.json') if n in names), None)
                        if mname:
                            manifest = _read_pack_manifest_bytes(archive.read(mname), pack_id)
                        files = [n for n in names if n.lower().endswith(('.png','.jpg','.jpeg','.webp')) and ('/skins/' in '/' + n.replace('\\','/'))]
                elif os.path.isdir(folder):
                    manifest = _manifest_from_folder(folder, pack_id)
                    for current, _, names in os.walk(folder):
                        for name in names:
                            full = os.path.join(current, name)
                            rel = os.path.relpath(full, folder).replace('\\','/')
                            if name.lower().endswith(('.png','.jpg','.jpeg','.webp')) and '/skins/' in '/' + rel:
                                files.append(rel)
            except (OSError, zipfile.BadZipFile, ValueError):
                continue
            kind = str((manifest or {}).get('pack-type', 'texture')).lower()
            if kind != 'skin':
                continue
            for filename in files:
                normalized = filename.replace('\\','/')
                marker = '/skins/'
                pos = normalized.lower().find(marker)
                rel = normalized[pos + len(marker):] if pos >= 0 else normalized
                if not rel or '..' in rel.split('/'):
                    continue
                label = os.path.splitext(os.path.basename(rel))[0]
                skins.append({"id": f"{pack_id}:{rel}", "name": label, "source": pack_id, "url": "/api/skins/" + pack_id + "/" + "/".join(__import__('urllib.parse').parse.quote(part, safe='') for part in rel.split('/'))})
    return jsonify({"skins": skins})

@app.route('/api/skins/<pack_id>/<path:skin_path>')
def get_pack_skin(pack_id, skin_path):
    if not _safe_id(pack_id) or not skin_path or '\\' in skin_path or any(part in ('', '.', '..') for part in skin_path.split('/')):
        abort(400)
    if pack_id == 'base':
        candidate = os.path.realpath(os.path.join(RESOURCE_DIR, 'static', 'assets', 'textures', 'player', 'skins', skin_path))
        base = os.path.realpath(os.path.join(RESOURCE_DIR, 'static', 'assets', 'textures', 'player', 'skins'))
        if candidate.startswith(base + os.sep) and os.path.isfile(candidate):
            return send_file(candidate, conditional=True, max_age=3600)
        abort(404)
    for root in ASSET_PACK_DIRS:
        zip_path = os.path.join(root, pack_id + '.zip')
        folder = os.path.join(root, pack_id)
        candidates = (f"assets/skins/{skin_path}", f"static/assets/skins/{skin_path}", f"assets/textures/player/skins/{skin_path}", f"static/assets/textures/player/skins/{skin_path}", f"skins/{skin_path}")
        if os.path.isfile(zip_path):
            try:
                with zipfile.ZipFile(zip_path) as archive:
                    names = set(archive.namelist())
                    name = next((n for n in candidates if n in names), None)
                    if name:
                        info = archive.getinfo(name)
                        if info.file_size > 8 * 1024 * 1024: abort(413)
                        return send_file(io.BytesIO(archive.read(name)), mimetype=__import__('mimetypes').guess_type(name)[0] or 'application/octet-stream', max_age=3600)
            except zipfile.BadZipFile:
                continue
        if os.path.isdir(folder):
            base = os.path.realpath(folder)
            for rel in candidates:
                target = os.path.realpath(os.path.join(base, rel))
                if target.startswith(base + os.sep) and os.path.isfile(target):
                    return send_file(target, conditional=True, max_age=3600)
    abort(404)

@app.route('/api/texture-packs/<pack_id>/textures/<path:asset_path>')
@app.route('/api/asset-packs/<pack_id>/assets/<path:asset_path>')
def get_texture_pack_asset(pack_id, asset_path):
    """Renvoie la texture du pack, puis retombe sur celle du jeu si absente."""
    if not _safe_id(pack_id) or asset_path.startswith('/') or '\\' in asset_path or any(part in ('.', '..') for part in asset_path.split('/')):
        abort(400)
    if pack_id != 'default':
        for root in TEXTURE_PACK_DIRS:
            zip_path = os.path.join(root, pack_id + '.zip')
            folder_path = os.path.join(root, pack_id)
            if os.path.isfile(zip_path):
                try:
                    with zipfile.ZipFile(zip_path) as archive:
                        candidates = (f"static/assets/{asset_path}", f"assets/{asset_path}", f"static/assets/textures/{asset_path}", f"assets/textures/{asset_path}", f"static/textures/{asset_path}", f"textures/{asset_path}", asset_path)
                        name = next((n for n in candidates if n in archive.namelist() and not n.startswith('/') and '..' not in n.split('/')), None)
                        if name:
                            info = archive.getinfo(name)
                            if info.file_size > 16 * 1024 * 1024:
                                abort(413)
                            data = archive.read(name)
                            mimetype = __import__('mimetypes').guess_type(asset_path)[0] or 'application/octet-stream'
                            return send_file(io.BytesIO(data), mimetype=mimetype, max_age=0)
                except zipfile.BadZipFile:
                    pass
            if os.path.isdir(folder_path):
                for relative in (os.path.join('static', 'assets', asset_path), os.path.join('assets', asset_path), os.path.join('static', 'assets', 'textures', asset_path), os.path.join('assets', 'textures', asset_path), os.path.join('static', 'textures', asset_path), os.path.join('textures', asset_path), asset_path):
                    candidate = os.path.realpath(os.path.join(folder_path, relative))
                    if candidate.startswith(os.path.realpath(folder_path) + os.sep) and os.path.isfile(candidate):
                        return send_file(candidate, max_age=0)
    asset_root = os.path.realpath(os.path.join(app.static_folder, 'assets'))
    candidates = [
        os.path.realpath(os.path.join(asset_root, asset_path)),
        os.path.realpath(os.path.join(asset_root, 'textures', asset_path)),
        os.path.realpath(os.path.join(asset_root, 'sounds', asset_path)),
    ]
    base = next((candidate for candidate in candidates if candidate.startswith(asset_root + os.sep) and os.path.isfile(candidate)), None)
    if not base and ('textures/' in asset_path or asset_path.startswith('textures/')):
        legacy_name = os.path.basename(asset_path)
        aliases = {'hign_grass_up.png': 'high_grass_up.png', 'cooper_block.png': 'raw_cooper_block.png'}
        lookup_name = aliases.get(legacy_name.lower(), legacy_name)
        matches = _get_legacy_texture_index().get(_texture_key(lookup_name), [])
        if len(matches) == 1:
            base = matches[0]
    if not base: abort(404)
    return send_file(base, mimetype=__import__('mimetypes').guess_type(base)[0], max_age=0)

def _read_shader_pack(zip_path, pack_id, include_source=False):
    """Lit un pack shader ZIP avec des limites strictes et des chemins internes sûrs."""
    try:
        if os.path.getsize(zip_path) > 32 * 1024 * 1024:
            return None
        with zipfile.ZipFile(zip_path) as archive:
            files = {info.filename: info for info in archive.infolist() if not info.is_dir()}
            manifest_info = files.get('manifest.json')
            if not manifest_info or manifest_info.file_size > 128 * 1024:
                return None
            manifest = json.loads(archive.read('manifest.json').decode('utf-8'))
            if not isinstance(manifest, dict):
                return None
            frag_name = manifest.get('fragment_shader', manifest.get('fragmentShader', 'fragment.glsl'))
            vert_name = manifest.get('vertex_shader', manifest.get('vertexShader'))
            def safe_shader_file(name):
                return (isinstance(name, str) and name in files and not name.startswith('/')
                        and '\\' not in name and all(part not in ('.', '..', '') for part in name.split('/'))
                        and name.lower().endswith(('.glsl', '.frag', '.vert'))
                        and files[name].file_size <= 512 * 1024)
            if not safe_shader_file(frag_name):
                return None
            if vert_name is not None and not safe_shader_file(vert_name):
                return None
            item = {
                'id': pack_id,
                'name': str(manifest.get('name', pack_id))[:120],
                'description': str(manifest.get('description', 'Shader personnalisé'))[:500],
                'version': str(manifest.get('version', '1.0.0'))[:40],
                'type': 'screen'
            }
            if include_source:
                item['fragment_shader'] = archive.read(frag_name).decode('utf-8')
                item['vertex_shader'] = archive.read(vert_name).decode('utf-8') if vert_name else None
            return item
    except (OSError, zipfile.BadZipFile, ValueError, KeyError, UnicodeDecodeError, json.JSONDecodeError):
        return None


@app.route('/api/shaders')
def list_shader_packs():
    packs, seen = [], set()
    for folder in SHADER_DIRS:
        if not os.path.isdir(folder):
            continue
        for entry in sorted(os.listdir(folder)):
            if not entry.lower().endswith('.zip'):
                continue
            pack_id = os.path.splitext(entry)[0]
            if not _safe_id(pack_id) or pack_id in seen:
                continue
            item = _read_shader_pack(os.path.join(folder, entry), pack_id)
            if item:
                packs.append(item)
                seen.add(pack_id)
    return jsonify({'shaders': packs})


@app.route('/api/shaders/<shader_id>')
def get_shader_pack(shader_id):
    if not _safe_id(shader_id):
        abort(400)
    for folder in SHADER_DIRS:
        candidate = os.path.realpath(os.path.join(folder, shader_id + '.zip'))
        if candidate.startswith(os.path.realpath(folder) + os.sep) and os.path.isfile(candidate):
            item = _read_shader_pack(candidate, shader_id, include_source=True)
            if item:
                return jsonify(item)
    abort(404)


@app.route('/api/mods')
def list_mods():
    mods, seen = [], set()
    for root in MOD_DIRS:
        if not os.path.isdir(root):
            continue
        for folder in sorted(os.listdir(root)):
            if not _safe_id(folder) or folder in seen:
                continue
            mod_path = os.path.join(root, folder)
            if not os.path.isdir(mod_path):
                continue
            manifest = _manifest_from_folder(mod_path, folder)
            if not manifest:
                continue
            if not _safe_id(str(manifest.get('id', folder))) or str(manifest.get('id', folder)) != folder:
                continue
            entry = manifest.get('entry', 'main.js')
            if not isinstance(entry, str) or not entry or entry.startswith('/') or '\\' in entry or any(part in ('.', '..', '') for part in entry.split('/')):
                continue
            dependencies = manifest.get('dependencies', [])
            if not isinstance(dependencies, list) or any(not isinstance(value, str) or not _safe_id(value) for value in dependencies):
                continue
            mods.append({
                "id": folder, "name": str(manifest.get("name", folder))[:120],
                "description": str(manifest.get("description", ""))[:500],
                "version": str(manifest.get("version", "1.0.0"))[:40],
                "entry": entry,
                "api_version": str(manifest.get("api_version", "1")),
                "author": str(manifest.get("author", "Inconnu"))[:120],
                "category": str(manifest.get("category", "Divers"))[:80],
                "compatibility": str(manifest.get("compatibility", "*"))[:40],
                "dependencies": dependencies[:64],
                "menu_settings": manifest.get("menu_settings", False) is True,
            })
            seen.add(folder)
    return jsonify({"mods": mods})

@app.route('/api/mods/<mod_id>/<path:asset_path>')
def get_mod_asset(mod_id, asset_path):
    if not _safe_id(mod_id) or asset_path.startswith('/') or '\\' in asset_path or any(part in ('.', '..') for part in asset_path.split('/')):
        abort(400)
    for root in MOD_DIRS:
        folder = os.path.realpath(os.path.join(root, mod_id))
        candidate = os.path.realpath(os.path.join(folder, asset_path))
        if candidate.startswith(folder + os.sep) and os.path.isfile(candidate):
            return send_file(candidate, max_age=0)
    abort(404)



@app.route('/api/worlds/<int:world_id>/block-data', methods=['GET', 'POST', 'DELETE'])
def world_block_data(world_id):
    db = get_db()
    if not get_world_or_404(db, world_id):
        db.close(); return jsonify({'error': 'Monde introuvable.'}), 404
    dimension = str(request.values.get('dimension', 'overworld'))[:80]
    try:
        x, y, z = (int(request.values.get(key)) for key in ('x', 'y', 'z'))
    except (TypeError, ValueError):
        db.close(); return jsonify({'error': 'Coordonnées x, y et z obligatoires.'}), 400
    if any(abs(value) > 2_000_000 for value in (x, y, z)):
        db.close(); return jsonify({'error': 'Coordonnées hors limites.'}), 400
    if request.method == 'GET':
        row = db.execute('SELECT data_json FROM block_data WHERE world_id=? AND dimension=? AND x=? AND y=? AND z=?', (world_id, dimension, x, y, z)).fetchone()
        db.close()
        return jsonify({'data': json.loads(row['data_json']) if row else {}})
    if request.method == 'DELETE':
        db.execute('DELETE FROM block_data WHERE world_id=? AND dimension=? AND x=? AND y=? AND z=?', (world_id, dimension, x, y, z))
        db.commit(); db.close(); return jsonify({'ok': True})
    payload = request.get_json(silent=True) or {}
    data = payload.get('data')
    if not isinstance(data, dict):
        db.close(); return jsonify({'error': 'data doit être un objet JSON.'}), 400
    try:
        encoded = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    except (TypeError, ValueError):
        db.close(); return jsonify({'error': 'Données JSON invalides.'}), 400
    if len(encoded.encode('utf-8')) > 65536:
        db.close(); return jsonify({'error': 'Données trop volumineuses (64 Ko maximum).'}), 413
    db.execute('''INSERT INTO block_data(world_id,dimension,x,y,z,data_json,updated_at) VALUES(?,?,?,?,?,?,?)
        ON CONFLICT(world_id,dimension,x,y,z) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at''',
        (world_id, dimension, x, y, z, encoded, utc_now()))
    db.commit(); db.close(); return jsonify({'ok': True})


CONTENT_ROOT = os.path.join(app.static_folder, 'data')
CONTENT_CATEGORIES = {'blocks', 'biomes', 'dimensions', 'recipes'}

@app.route('/api/content/<category>')
def get_yaml_content(category):
    if category not in CONTENT_CATEGORIES:
        abort(404)
    folder = os.path.realpath(os.path.join(CONTENT_ROOT, category))
    if not os.path.isdir(folder):
        return jsonify({'files': []})
    result = []
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith(('.yml', '.yaml')):
            continue
        path = os.path.realpath(os.path.join(folder, name))
        if not path.startswith(folder + os.sep) or not os.path.isfile(path):
            continue
        try:
            with open(path, 'r', encoding='utf-8') as stream:
                data = yaml.safe_load(stream)
            if data is not None:
                result.append({'file': name, 'data': data})
        except yaml.YAMLError as error:
            app.logger.exception('YAML invalide : %s', name)
            return jsonify({'error': f'YAML invalide dans {name}', 'detail': str(error)}), 500
    return jsonify({'files': result})

@app.route('/api/modules')
def get_modules():
    js_root = os.path.join(app.static_folder, 'js')
    def js_files(relative, exclude=()):
        folder = os.path.join(js_root, relative)
        if not os.path.isdir(folder):
            return []
        return sorted(name for name in os.listdir(folder)
                      if name.lower().endswith('.js') and name.lower() not in exclude)
    return jsonify({
        'blocks': [],
        'blockBehaviors': js_files('world/blocks', ('register.js',)),
        'itemBehaviors': js_files('world/items', ('register.js',)),
        'features': js_files('game/features', ('register.js', 'content-registry.js')),
        'mobs': [],
        'dimensions': [{'id': 'overworld'}],
        'recipes': []
    })

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('LA_PLAINE_PORT', '5000')), debug=False, use_reloader=False)
