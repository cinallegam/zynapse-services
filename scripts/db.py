#!/usr/bin/env python3
"""
Shared SQLite database layer for Zynapse-KG.

Provides FTS5 keyword search, sqlite-vec vector search, and hybrid RRF ranking.
All consumers (MCP server, web UI, CLI) import this module.

Schema:
  nodes        — entity table (id, label, type, description, source, metadata)
  edges        — relationship table (source, target, label, weight, metadata)
  entity_fts   — FTS5 virtual table for BM25 keyword search
  vec_nodes    — sqlite-vec virtual table for cosine similarity search
  meta         — key/value metadata (version, built_at, counts, model)
  documents    — source document content + metadata
  document_fts — FTS5 virtual table for document content search
  extractions  — raw extraction JSONs from Claude/Gemini
"""

import hashlib
import json
import re
import sqlite3
import struct
import threading
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE / "data" / "graph" / "kg.db"

# ── Embedding model (lazy) ──────────────────────────────────

_model = None
_model_lock = threading.Lock()
_model_loading = False


def get_model():
    """Lazy-load sentence-transformers model (thread-safe)."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:  # double-checked locking
                from sentence_transformers import SentenceTransformer
                _model = SentenceTransformer("all-MiniLM-L6-v2")
    return _model


def warmup_model():
    """Pre-load embedding model in background thread. Non-blocking."""
    global _model_loading
    with _model_lock:
        if _model is not None or _model_loading:
            return
        _model_loading = True

    def _load():
        global _model_loading
        try:
            get_model()
        finally:
            with _model_lock:
                _model_loading = False

    t = threading.Thread(target=_load, daemon=True, name="model-warmup")
    t.start()


def model_ready() -> bool:
    """Check if embedding model is loaded and ready (non-blocking)."""
    return _model is not None


def embed_text(text: str) -> list[float]:
    """Embed a single text string. Returns 384-dim float list."""
    return get_model().encode(text).tolist()


def serialize_float32(vec: list[float]) -> bytes:
    """Pack float list into bytes for sqlite-vec."""
    return struct.pack(f"{len(vec)}f", *vec)


# ── Connection ──────────────────────────────────────────────

def get_db(path=None, check_same_thread: bool = True) -> sqlite3.Connection:
    """Open SQLite connection with sqlite-vec loaded, WAL mode, FK on."""
    db_path = str(path or DEFAULT_DB_PATH)
    conn = sqlite3.connect(db_path, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")

    # Load sqlite-vec extension
    conn.enable_load_extension(True)
    try:
        import sqlite_vec
        sqlite_vec.load(conn)
    except Exception:
        pass  # vec_nodes won't work, but FTS5 still will
    conn.enable_load_extension(False)

    return conn


# ── Schema ──────────────────────────────────────────────────

def init_schema(conn: sqlite3.Connection):
    """Create all tables if they don't exist."""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS nodes (
            id TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            type TEXT DEFAULT '',
            description TEXT DEFAULT '',
            source TEXT DEFAULT '',
            metadata TEXT DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS edges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL REFERENCES nodes(id),
            target TEXT NOT NULL REFERENCES nodes(id),
            label TEXT NOT NULL,
            weight REAL DEFAULT 1.0,
            metadata TEXT DEFAULT '{}'
        );

        CREATE INDEX IF NOT EXISTS idx_nodes_type ON nodes(type);
        CREATE INDEX IF NOT EXISTS idx_edges_source ON edges(source);
        CREATE INDEX IF NOT EXISTS idx_edges_target ON edges(target);
        CREATE INDEX IF NOT EXISTS idx_edges_label ON edges(label);

        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT
        );

        CREATE TABLE IF NOT EXISTS documents (
            filename TEXT PRIMARY KEY,
            content TEXT NOT NULL,
            source TEXT DEFAULT '',
            doc_type TEXT DEFAULT '',
            topic TEXT DEFAULT '',
            processed_at TEXT DEFAULT '',
            size_bytes INTEGER DEFAULT 0,
            hash TEXT DEFAULT '',
            ingested_at TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS extractions (
            filename TEXT PRIMARY KEY,
            doc_filename TEXT DEFAULT '',
            source TEXT DEFAULT '',
            extracted_at TEXT DEFAULT '',
            entity_count INTEGER DEFAULT 0,
            relationship_count INTEGER DEFAULT 0,
            raw_json TEXT NOT NULL
        );
    """)

    # FTS5 — can't use IF NOT EXISTS, so check manually
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}

    if "entity_fts" not in tables:
        conn.execute("""
            CREATE VIRTUAL TABLE entity_fts USING fts5(
                id, label, type, description,
                content='nodes',
                content_rowid='rowid'
            )
        """)

    if "document_fts" not in tables:
        conn.execute("""
            CREATE VIRTUAL TABLE document_fts USING fts5(
                filename, content, source, topic,
                content='documents',
                content_rowid='rowid'
            )
        """)

    # FTS5 sync triggers — keep entity_fts and document_fts in sync
    # with their content tables on INSERT/DELETE/UPDATE
    triggers = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='trigger'"
    ).fetchall()}

    # Check each trigger individually to avoid partial creation issues
    _node_triggers = {
        "nodes_ai": """CREATE TRIGGER nodes_ai AFTER INSERT ON nodes BEGIN
            INSERT INTO entity_fts(rowid, id, label, type, description)
            VALUES (new.rowid, new.id, new.label, new.type, new.description);
        END""",
        "nodes_ad": """CREATE TRIGGER nodes_ad AFTER DELETE ON nodes BEGIN
            INSERT INTO entity_fts(entity_fts, rowid, id, label, type, description)
            VALUES ('delete', old.rowid, old.id, old.label, old.type, old.description);
        END""",
        "nodes_au": """CREATE TRIGGER nodes_au AFTER UPDATE ON nodes BEGIN
            INSERT INTO entity_fts(entity_fts, rowid, id, label, type, description)
            VALUES ('delete', old.rowid, old.id, old.label, old.type, old.description);
            INSERT INTO entity_fts(rowid, id, label, type, description)
            VALUES (new.rowid, new.id, new.label, new.type, new.description);
        END""",
    }
    _doc_triggers = {
        "docs_ai": """CREATE TRIGGER docs_ai AFTER INSERT ON documents BEGIN
            INSERT INTO document_fts(rowid, filename, content, source, topic)
            VALUES (new.rowid, new.filename, new.content, new.source, new.topic);
        END""",
        "docs_ad": """CREATE TRIGGER docs_ad AFTER DELETE ON documents BEGIN
            INSERT INTO document_fts(document_fts, rowid, filename, content, source, topic)
            VALUES ('delete', old.rowid, old.filename, old.content, old.source, old.topic);
        END""",
        "docs_au": """CREATE TRIGGER docs_au AFTER UPDATE ON documents BEGIN
            INSERT INTO document_fts(document_fts, rowid, filename, content, source, topic)
            VALUES ('delete', old.rowid, old.filename, old.content, old.source, old.topic);
            INSERT INTO document_fts(rowid, filename, content, source, topic)
            VALUES (new.rowid, new.filename, new.content, new.source, new.topic);
        END""",
    }
    for trig_name, trig_sql in {**_node_triggers, **_doc_triggers}.items():
        if trig_name not in triggers:
            conn.execute(trig_sql)

    # sqlite-vec
    if "vec_nodes" not in tables:
        try:
            conn.execute("""
                CREATE VIRTUAL TABLE vec_nodes USING vec0(
                    id TEXT PRIMARY KEY,
                    embedding float[384]
                )
            """)
        except Exception:
            pass  # sqlite-vec not available

    conn.commit()


def _safe_meta(raw: str) -> dict:
    """Parse metadata JSON safely, returning {} on malformed input."""
    try:
        return json.loads(raw or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}


# ── Write ───────────────────────────────────────────────────

def upsert_node(conn, id: str, label: str, type: str = "",
                description: str = "", source: str = "", metadata: str = "{}"):
    """Insert or update a node and sync FTS5 via triggers.

    Uses ON CONFLICT DO UPDATE instead of INSERT OR REPLACE to fire
    the UPDATE trigger (not DELETE+INSERT), keeping FTS5 content-sync
    consistent with the nodes table rowid.
    """
    conn.execute(
        "INSERT INTO nodes (id, label, type, description, source, metadata) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET "
        "  label=excluded.label, type=excluded.type, "
        "  description=excluded.description, source=excluded.source, "
        "  metadata=excluded.metadata",
        (id, label, type, description, source, metadata),
    )


def upsert_edge(conn, source: str, target: str, label: str,
                weight: float = 1.0, metadata: str = "{}"):
    """Insert an edge (allows duplicates with different labels)."""
    conn.execute(
        "INSERT INTO edges (source, target, label, weight, metadata) "
        "VALUES (?, ?, ?, ?, ?)",
        (source, target, label, weight, metadata),
    )


def rebuild_fts(conn):
    """Rebuild FTS5 index from nodes table."""
    conn.execute("INSERT INTO entity_fts(entity_fts) VALUES('rebuild')")
    conn.commit()


# ── Documents ──────────────────────────────────────────────

def upsert_document(conn, filename: str, content: str, source: str = "",
                    doc_type: str = "", topic: str = "", processed_at: str = "",
                    hash_val: str = ""):
    """Insert or update a document and sync document_fts via triggers."""
    content = content or ""
    if not hash_val:
        hash_val = hashlib.sha256(content.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    size = len(content.encode("utf-8"))
    conn.execute(
        "INSERT INTO documents "
        "(filename, content, source, doc_type, topic, processed_at, size_bytes, hash, ingested_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(filename) DO UPDATE SET "
        "  content=excluded.content, source=excluded.source, "
        "  doc_type=excluded.doc_type, topic=excluded.topic, "
        "  processed_at=excluded.processed_at, size_bytes=excluded.size_bytes, "
        "  hash=excluded.hash, ingested_at=excluded.ingested_at",
        (filename, content, source, doc_type, topic, processed_at,
         size, hash_val, now),
    )


def search_documents(conn, query: str, limit: int = 10) -> list[dict]:
    """FTS5 search on document content. Returns filename + snippet."""
    fts_query = _build_fts_query(query)
    if not fts_query:
        return []
    try:
        rows = conn.execute(
            "SELECT d.filename, d.source, d.topic, d.doc_type, d.size_bytes, "
            "       snippet(document_fts, 1, '>>>', '<<<', '...', 40) as snippet, "
            "       document_fts.rank "
            "FROM document_fts "
            "JOIN documents d ON d.rowid = document_fts.rowid "
            "WHERE document_fts MATCH ? "
            "ORDER BY document_fts.rank "
            "LIMIT ?",
            (fts_query, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.OperationalError:
        # Fallback to LIKE if FTS query syntax fails
        q = f"%{_escape_like(query.lower())}%"
        rows = conn.execute(
            "SELECT filename, source, topic, doc_type, size_bytes "
            "FROM documents WHERE LOWER(content) LIKE ? ESCAPE '\\' LIMIT ?",
            (q, limit),
        ).fetchall()
        results = []
        for r in rows:
            d = dict(r)
            d.setdefault("snippet", "")
            d.setdefault("rank", 0.0)
            results.append(d)
        return results


def get_document(conn, filename: str) -> dict | None:
    """Fetch single document by filename (fuzzy match)."""
    # Try exact match first
    row = conn.execute(
        "SELECT * FROM documents WHERE filename = ?", (filename,)
    ).fetchone()
    if row:
        return dict(row)
    # Fuzzy match
    q = filename.lower()
    row = conn.execute(
        "SELECT * FROM documents WHERE LOWER(filename) LIKE ? ESCAPE '\\' LIMIT 1",
        (f"%{_escape_like(q)}%",),
    ).fetchone()
    return dict(row) if row else None


def _parse_doc_sections(text: str) -> list[dict]:
    """Parse a document into sections by ## and ### headings."""
    lines = text.split("\n")
    sections = []
    current = {"heading": "(header)", "level": 0, "start": 0, "lines": []}

    for i, line in enumerate(lines):
        m = re.match(r'^(#{2,3})\s+(.+)', line)
        if m:
            # Only append header section if it has content
            if current["lines"] or current["heading"] != "(header)":
                current["line_count"] = len(current["lines"])
                current["preview"] = " ".join(current["lines"][:3]).strip()[:150]
                sections.append(current)
            current = {
                "heading": m.group(2).strip(),
                "level": len(m.group(1)),
                "start": i,
                "lines": [],
            }
        else:
            stripped = line.strip()
            if stripped:
                current["lines"].append(stripped)

    current["line_count"] = len(current["lines"])
    current["preview"] = " ".join(current["lines"][:3]).strip()[:150]
    sections.append(current)
    return sections


def get_document_section(conn, filename: str, section_heading: str) -> dict | None:
    """Parse sections from stored document content and return matching section."""
    doc = get_document(conn, filename)
    if not doc:
        return None

    text = doc["content"]
    lines = text.split("\n")
    sections = _parse_doc_sections(text)

    sq = section_heading.lower().strip()
    target = None
    for s in sections:
        if s["level"] >= 2 and sq in s["heading"].lower():
            target = s
            break

    if not target:
        return {
            "error": f"Section '{section_heading}' not found",
            "available_sections": [s["heading"] for s in sections if s["level"] >= 2],
        }

    start = target["start"]
    end = len(lines)
    for s in sections:
        if s["start"] > start and s["level"] <= target["level"]:
            end = s["start"]
            break

    content = "\n".join(lines[start:end]).strip()
    return {
        "source": doc["filename"],
        "section": target["heading"],
        "content": content,
        "char_count": len(content),
    }


def list_documents(conn) -> list[dict]:
    """All documents with metadata + linked entity count."""
    rows = conn.execute(
        "SELECT filename, source, doc_type, topic, processed_at, size_bytes, hash "
        "FROM documents ORDER BY filename"
    ).fetchall()
    docs = []
    for r in rows:
        d = dict(r)
        d["size_kb"] = round((d["size_bytes"] or 0) / 1024, 1)
        docs.append(d)
    return docs


def get_document_hash(conn, filename: str) -> str | None:
    """Get document hash for change detection (replaces hash_util.py)."""
    row = conn.execute(
        "SELECT hash FROM documents WHERE filename = ?", (filename,)
    ).fetchone()
    return row["hash"] if row else None


# ── Extractions ────────────────────────────────────────────

def upsert_extraction(conn, filename: str, doc_filename: str = "",
                      source: str = "", extracted_at: str = "",
                      raw_json: str = "{}"):
    """Insert or replace extraction JSON."""
    try:
        data = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        data = {}
    entity_count = len(data.get("entities", []))
    relationship_count = len(data.get("relationships", []))
    conn.execute(
        "INSERT OR REPLACE INTO extractions "
        "(filename, doc_filename, source, extracted_at, entity_count, relationship_count, raw_json) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (filename, doc_filename, source, extracted_at, entity_count, relationship_count, raw_json),
    )


def get_extraction(conn, filename: str) -> dict | None:
    """Fetch extraction by filename."""
    row = conn.execute(
        "SELECT * FROM extractions WHERE filename = ?", (filename,)
    ).fetchone()
    return dict(row) if row else None


def list_extractions(conn) -> list[dict]:
    """All extractions with entity/relationship counts."""
    rows = conn.execute(
        "SELECT filename, doc_filename, source, extracted_at, entity_count, relationship_count "
        "FROM extractions ORDER BY filename"
    ).fetchall()
    return [dict(r) for r in rows]


def rebuild_document_fts(conn):
    """Rebuild document FTS5 index."""
    conn.execute("INSERT INTO document_fts(document_fts) VALUES('rebuild')")
    conn.commit()


def embed_all_nodes(conn, model=None):
    """Generate embeddings for all nodes and insert into vec_nodes."""
    if model is None:
        model = get_model()

    rows = conn.execute("SELECT id, label, type, description FROM nodes").fetchall()
    if not rows:
        return 0

    # Check if vec_nodes exists
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}
    if "vec_nodes" not in tables:
        return 0

    # Clear existing
    conn.execute("DELETE FROM vec_nodes")

    # Build text for each node
    texts = []
    ids = []
    for r in rows:
        text = f"{r['label']} ({r['type']}): {r['description']}"
        texts.append(text)
        ids.append(r["id"])

    # Batch encode
    embeddings = model.encode(texts, show_progress_bar=False, batch_size=128)

    # Insert
    for node_id, emb in zip(ids, embeddings):
        conn.execute(
            "INSERT INTO vec_nodes (id, embedding) VALUES (?, ?)",
            (node_id, serialize_float32(emb.tolist())),
        )

    conn.commit()
    return len(ids)


def set_meta(conn, key: str, value: str):
    conn.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
        (key, value),
    )
    conn.commit()


def get_meta(conn, key: str):
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


# ── Read: Search ────────────────────────────────────────────

def _row_to_dict(row) -> dict:
    """Convert sqlite3.Row to plain dict."""
    return dict(row) if row else {}


def _node_row_to_dict(row) -> dict:
    """Convert a nodes table row to the format consumers expect."""
    if not row:
        return {}
    d = dict(row)
    # Parse sources from metadata or source field
    sources = []
    if d.get("source"):
        sources = [s.strip() for s in d["source"].split(",") if s.strip()]
    d["sources"] = sources
    # Parse metadata JSON
    try:
        meta = json.loads(d.get("metadata", "{}"))
    except (json.JSONDecodeError, TypeError):
        meta = {}
    d["mentions"] = meta.get("mentions", 1)
    return d


def get_node(conn, node_id: str) -> dict | None:
    """Fetch a single node by id. Returns None if not found."""
    row = conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()
    return _node_row_to_dict(row) if row else None


def search(conn, query: str, entity_type: str = "", limit: int = 20) -> list[dict]:
    """FTS5 BM25 keyword search."""
    # Escape FTS5 special chars and build query
    fts_query = _build_fts_query(query)
    if not fts_query:
        return []

    try:
        if entity_type:
            rows = conn.execute(
                "SELECT e.id, e.label, e.type, e.description, e.source, e.metadata, "
                "       entity_fts.rank "
                "FROM entity_fts "
                "JOIN nodes e ON e.rowid = entity_fts.rowid "
                "WHERE entity_fts MATCH ? AND e.type = ? COLLATE NOCASE "
                "ORDER BY entity_fts.rank "
                "LIMIT ?",
                (fts_query, entity_type, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT e.id, e.label, e.type, e.description, e.source, e.metadata, "
                "       entity_fts.rank "
                "FROM entity_fts "
                "JOIN nodes e ON e.rowid = entity_fts.rowid "
                "WHERE entity_fts MATCH ? "
                "ORDER BY entity_fts.rank "
                "LIMIT ?",
                (fts_query, limit),
            ).fetchall()
    except sqlite3.OperationalError:
        # Fallback to LIKE search if FTS query syntax fails
        return _search_like(conn, query, entity_type, limit)

    return [_node_row_to_dict(r) for r in rows]


def _build_fts_query(query: str) -> str:
    """Build FTS5 query from user input. Handles special chars."""
    # Split into words, quote each to handle special chars
    words = query.strip().split()
    if not words:
        return ""
    # Use OR to match any word, quote each term
    parts = []
    for w in words:
        # Remove FTS5 special chars (keep .+# for C++, C#, .NET etc.)
        clean = "".join(c for c in w if c.isalnum() or c in "-_.+#")
        if clean and any(c.isalnum() for c in clean):
            parts.append(f'"{clean}"')
    return " OR ".join(parts) if parts else ""


def _escape_like(s: str) -> str:
    """Escape LIKE wildcards in user input."""
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _search_like(conn, query: str, entity_type: str = "", limit: int = 20) -> list[dict]:
    """Fallback LIKE search when FTS fails."""
    q = f"%{_escape_like(query.lower())}%"
    if entity_type:
        rows = conn.execute(
            "SELECT * FROM nodes WHERE "
            "(LOWER(label) LIKE ? ESCAPE '\\' OR LOWER(description) LIKE ? ESCAPE '\\') "
            "AND type = ? COLLATE NOCASE LIMIT ?",
            (q, q, entity_type, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM nodes WHERE "
            "LOWER(label) LIKE ? ESCAPE '\\' OR LOWER(description) LIKE ? ESCAPE '\\' LIMIT ?",
            (q, q, limit),
        ).fetchall()
    return [_node_row_to_dict(r) for r in rows]


def search_hybrid(conn, query: str, embedding: list[float] = None,
                   entity_type: str = "", limit: int = 20, k: int = 60) -> list[dict]:
    """Reciprocal Rank Fusion: FTS5 + vec_nodes cosine."""
    scores = {}

    # 1. FTS5 search
    fts_results = search(conn, query, entity_type, limit=limit * 2)
    for rank, node in enumerate(fts_results):
        scores[node["id"]] = scores.get(node["id"], 0) + 1.0 / (k + rank)

    # 2. Vector search (if embedding provided and vec_nodes exists)
    if embedding:
        try:
            vec_rows = conn.execute(
                "SELECT id, distance FROM vec_nodes "
                "WHERE embedding MATCH ? AND k = ?",
                (serialize_float32(embedding), limit * 2),
            ).fetchall()
            # Batch fetch types for filtering
            if entity_type and vec_rows:
                vec_ids = [r["id"] for r in vec_rows]
                ph = ",".join("?" * len(vec_ids))
                type_rows = conn.execute(
                    f"SELECT id, type FROM nodes WHERE id IN ({ph})", vec_ids
                ).fetchall()
                type_map = {r["id"]: r["type"] for r in type_rows}
            else:
                type_map = None
            filtered_rank = 0
            for row in vec_rows:
                node_id = row["id"]
                if type_map is not None:
                    if type_map.get(node_id, "").lower() != entity_type.lower():
                        continue
                scores[node_id] = scores.get(node_id, 0) + 1.0 / (k + filtered_rank)
                filtered_rank += 1
        except sqlite3.OperationalError:
            pass  # vec_nodes not available, rely on FTS only

    # 3. Sort by combined RRF score, batch fetch
    top_ids = sorted(scores, key=scores.get, reverse=True)[:limit]
    if not top_ids:
        return []
    placeholders = ",".join("?" * len(top_ids))
    rows = conn.execute(
        f"SELECT * FROM nodes WHERE id IN ({placeholders})", top_ids
    ).fetchall()
    node_map = {r["id"]: _node_row_to_dict(r) for r in rows}
    return [node_map[nid] for nid in top_ids if nid in node_map]


# ── Read: Graph traversal ──────────────────────────────────

def _normalize_name(name: str) -> str:
    import unicodedata
    name = unicodedata.normalize("NFC", name)
    return name.strip().lower().replace("_", " ").replace("-", " ")


def _resolve_id(conn, name: str) -> str:
    """Resolve a user-provided name to an actual node id via exact or fuzzy match."""
    norm = _normalize_name(name)
    row = conn.execute("SELECT id FROM nodes WHERE id = ?", (norm,)).fetchone()
    if row:
        return row["id"]
    # Fuzzy match
    row = conn.execute(
        "SELECT id FROM nodes WHERE LOWER(label) LIKE ? ESCAPE '\\' ORDER BY LENGTH(label) LIMIT 1",
        (f"%{_escape_like(norm)}%",),
    ).fetchone()
    return row["id"] if row else norm


def get_neighbors(conn, entity_name: str, max_depth: int = 1) -> dict:
    """BFS traversal to find neighbors up to max_depth."""
    name_norm = _resolve_id(conn, entity_name)

    visited = set()
    queue = deque([(name_norm, 0)])
    visited.add(name_norm)
    result_nodes = []
    result_edges = []
    seen_edges = set()  # (source, target, label) dedup

    while queue:
        current, depth = queue.popleft()
        node = get_node(conn, current)
        if node:
            result_nodes.append(node)

        if depth >= max_depth:
            continue

        # Find edges involving current node
        edges = conn.execute(
            "SELECT e.*, ns.label as source_label, nt.label as target_label "
            "FROM edges e "
            "LEFT JOIN nodes ns ON e.source = ns.id "
            "LEFT JOIN nodes nt ON e.target = nt.id "
            "WHERE e.source = ? OR e.target = ?",
            (current, current),
        ).fetchall()

        for e in edges:
            edge_key = (e["source"], e["target"], e["label"])
            if edge_key in seen_edges:
                # Still traverse neighbor even if edge is duplicate
                neighbor = e["target"] if e["source"] == current else e["source"]
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, depth + 1))
                continue
            seen_edges.add(edge_key)
            edge_dict = {
                "source": e["source"],
                "target": e["target"],
                "relation": e["label"],
                "description": _safe_meta(e["metadata"]).get("description", ""),
            }
            result_edges.append(edge_dict)

            neighbor = e["target"] if e["source"] == current else e["source"]
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, depth + 1))

    return {
        "center": entity_name,
        "nodes": result_nodes,
        "edges": result_edges,
        "depth": max_depth,
    }


def find_path(conn, entity_a: str, entity_b: str) -> dict:
    """BFS shortest path between two entities."""
    a = _resolve_id(conn, entity_a)
    b = _resolve_id(conn, entity_b)

    # Build adjacency from DB
    all_edges = conn.execute("SELECT source, target, label FROM edges").fetchall()
    adj = defaultdict(list)
    edge_map = {}
    for e in all_edges:
        adj[e["source"]].append(e["target"])
        adj[e["target"]].append(e["source"])
        # setdefault preserves the first edge per direction (avoids overwrite)
        edge_map.setdefault((e["source"], e["target"]), e)
        edge_map.setdefault((e["target"], e["source"]), e)

    # BFS
    visited = {a}
    queue = deque([(a, [a])])
    while queue:
        current, path = queue.popleft()
        if current == b:
            steps = []
            for i in range(len(path) - 1):
                edge = edge_map.get((path[i], path[i + 1])) or edge_map.get((path[i + 1], path[i]))
                src_node = get_node(conn, path[i])
                tgt_node = get_node(conn, path[i + 1])
                src_label = src_node.get("label", path[i]) if src_node else path[i]
                tgt_label = tgt_node.get("label", path[i + 1]) if tgt_node else path[i + 1]
                rel = edge["label"] if edge else "?"
                steps.append(f"{src_label} --[{rel}]--> {tgt_label}")
            return {
                "found": True,
                "path_length": len(path) - 1,
                "path": steps,
            }

        for neighbor in adj[current]:
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, path + [neighbor]))

    return {"found": False, "message": f"No path between '{entity_a}' and '{entity_b}'"}


def explain_concept(conn, entity_name: str) -> dict:
    """Full entity info + all incoming/outgoing edges."""
    name_norm = _normalize_name(entity_name)
    entity = get_node(conn, name_norm)

    if not entity:
        # Fuzzy match
        row = conn.execute(
            "SELECT * FROM nodes WHERE LOWER(label) LIKE ? ESCAPE '\\' ORDER BY LENGTH(label) LIMIT 1",
            (f"%{_escape_like(name_norm)}%",),
        ).fetchone()
        if row:
            entity = _node_row_to_dict(row)
            name_norm = entity["id"]
        else:
            return {"error": f"Entity '{entity_name}' not found"}

    # Gather relationships
    outgoing = conn.execute(
        "SELECT e.label as relation, e.target, e.metadata, "
        "       n.label as target_label, n.type as target_type "
        "FROM edges e JOIN nodes n ON e.target = n.id "
        "WHERE e.source = ?",
        (name_norm,),
    ).fetchall()

    incoming = conn.execute(
        "SELECT e.label as relation, e.source, e.metadata, "
        "       n.label as source_label, n.type as source_type "
        "FROM edges e JOIN nodes n ON e.source = n.id "
        "WHERE e.target = ?",
        (name_norm,),
    ).fetchall()

    return {
        "entity": entity,
        "incoming_relationships": [
            {
                "relation": r["relation"],
                "source": r["source_label"],
                "source_type": r["source_type"],
                "description": _safe_meta(r["metadata"]).get("description", ""),
            }
            for r in incoming
        ],
        "outgoing_relationships": [
            {
                "relation": r["relation"],
                "target": r["target_label"],
                "target_type": r["target_type"],
                "description": _safe_meta(r["metadata"]).get("description", ""),
            }
            for r in outgoing
        ],
        "total_connections": len(incoming) + len(outgoing),
    }


def list_by_type(conn, entity_type: str) -> dict:
    """All nodes of a given type, sorted by connection count."""
    rows = conn.execute(
        "SELECT n.*, "
        "  (SELECT COUNT(*) FROM edges WHERE source = n.id OR target = n.id) as connections "
        "FROM nodes n "
        "WHERE n.type = ? COLLATE NOCASE "
        "ORDER BY connections DESC",
        (entity_type.strip(),),
    ).fetchall()

    entities = []
    for r in rows:
        d = _node_row_to_dict(r)
        d["connections"] = r["connections"]
        entities.append(d)

    return {
        "type": entity_type,
        "count": len(entities),
        "entities": entities,
    }


def query_graph(conn, question: str, embedding: list[float] = None) -> dict:
    """Hybrid search with keyword extraction, returning context."""
    # Get relevant nodes via hybrid search
    if embedding:
        top_nodes = search_hybrid(conn, question, embedding, limit=10)
    else:
        top_nodes = search(conn, question, limit=10)

    if not top_nodes:
        return {
            "question": question,
            "relevant_entities": 0,
            "relevant_relationships": 0,
            "context": "No relevant entities found.",
        }

    top_ids = {n["id"] for n in top_nodes}

    # Find edges connecting the top nodes
    placeholders = ",".join("?" * len(top_ids))
    relevant_edges = conn.execute(
        f"SELECT e.source, e.target, e.label as relation, "
        f"       ns.label as source_label, nt.label as target_label "
        f"FROM edges e "
        f"JOIN nodes ns ON e.source = ns.id "
        f"JOIN nodes nt ON e.target = nt.id "
        f"WHERE e.source IN ({placeholders}) OR e.target IN ({placeholders}) "
        f"LIMIT 30",
        list(top_ids) + list(top_ids),
    ).fetchall()

    context_parts = []
    for n in top_nodes:
        context_parts.append(f"[{n.get('type', '')}] {n['label']}: {n.get('description', 'N/A')}")
    context_parts.append("")
    for e in relevant_edges:
        context_parts.append(f"  {e['source_label']} --[{e['relation']}]--> {e['target_label']}")

    return {
        "question": question,
        "relevant_entities": len(top_nodes),
        "relevant_relationships": len(relevant_edges),
        "context": "\n".join(context_parts),
    }


# ── Read: Stats & dump ─────────────────────────────────────

def get_stats(conn) -> dict:
    """Graph statistics from SQL."""
    total_nodes = conn.execute("SELECT COUNT(*) as c FROM nodes").fetchone()["c"]
    total_edges = conn.execute("SELECT COUNT(*) as c FROM edges").fetchone()["c"]

    type_rows = conn.execute(
        "SELECT type, COUNT(*) as c FROM nodes GROUP BY type ORDER BY c DESC"
    ).fetchall()
    type_counts = {r["type"]: r["c"] for r in type_rows}

    rel_rows = conn.execute(
        "SELECT label, COUNT(*) as c FROM edges GROUP BY label ORDER BY c DESC"
    ).fetchall()
    rel_counts = {r["label"]: r["c"] for r in rel_rows}

    # Most connected
    top_connected = conn.execute(
        "SELECT n.id, n.label, "
        "  (SELECT COUNT(*) FROM edges WHERE source = n.id OR target = n.id) as cnt "
        "FROM nodes n ORDER BY cnt DESC LIMIT 10"
    ).fetchall()

    # Sources
    all_sources = set()
    for row in conn.execute("SELECT source FROM nodes WHERE source != ''").fetchall():
        for s in row["source"].split(","):
            s = s.strip()
            if s:
                all_sources.add(s)

    return {
        "total_nodes": total_nodes,
        "total_edges": total_edges,
        "total_sources": len(all_sources),
        "sources": sorted(all_sources),
        "entity_types": type_counts,
        "relationship_types": rel_counts,
        "most_connected": [
            {"name": r["label"], "connections": r["cnt"]}
            for r in top_connected
        ],
    }


def get_all_nodes(conn) -> list[dict]:
    """Full node dump for web UI."""
    rows = conn.execute("SELECT * FROM nodes").fetchall()
    return [_node_row_to_dict(r) for r in rows]


def get_all_edges(conn) -> list[dict]:
    """Full edge dump for web UI."""
    rows = conn.execute("SELECT * FROM edges").fetchall()
    results = []
    for r in rows:
        meta = _safe_meta(r["metadata"])
        results.append({
            "source": r["source"],
            "target": r["target"],
            "relation": r["label"],
            "description": meta.get("description", ""),
            "doc_source": meta.get("doc_source", ""),
        })
    return results


def db_exists(path=None) -> bool:
    """Check if the SQLite database file exists."""
    db_path = path or DEFAULT_DB_PATH
    return Path(db_path).exists()
