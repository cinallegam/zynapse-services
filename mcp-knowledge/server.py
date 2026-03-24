#!/usr/bin/env python3
"""
MCP Server for Zynapse-KG — AI tools query the knowledge graph.

Tools:
  search_entities    — find entities by name, type, or keyword (hybrid: FTS5 + vector)
  get_neighbors      — get connected entities (1 hop)
  find_path           — find connection path between two entities
  query_graph        — natural language graph query (hybrid search)
  get_stats          — graph statistics
  explain_concept    — get entity + all context for understanding
  list_by_type       — list all entities of a given type

Usage:
  python3 mcp-knowledge/server.py

Configure in .mcp.json:
  {"mcpServers": {"zynapse-kg": {"command": "python3", "args": ["mcp-knowledge/server.py"]}}}
"""

import json
import sys
import threading
from pathlib import Path
from collections import defaultdict

BASE = Path(__file__).resolve().parent.parent
GRAPH_DIR = BASE / "data" / "graph"
DOCS_DIR = BASE / "data" / "documents"

# Add project root to path for scripts.db import
sys.path.insert(0, str(BASE))
from scripts import db

# ── Lazy DB connection & embedding ─────────────────────────

_local = threading.local()


def _get_conn():
    """Get or create DB connection, auto-refreshed when DB file changes.
    Thread-safe: each thread gets its own SQLite connection via thread-local storage.
    In stdio mode (single-threaded), this still works correctly."""
    db_path = db.DEFAULT_DB_PATH
    try:
        current_mtime = db_path.stat().st_mtime
    except (FileNotFoundError, OSError):
        conn = getattr(_local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            _local.conn = None
            _local.conn_mtime = 0.0
        return None
    conn = getattr(_local, "conn", None)
    mtime = getattr(_local, "conn_mtime", 0.0)
    if conn is None or current_mtime != mtime:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        _local.conn = db.get_db(check_same_thread=False)
        _local.conn_mtime = current_mtime
    return _local.conn


def _get_embedding(text: str):
    """Get embedding if model is ready; returns None to fall back to FTS-only."""
    if not db.model_ready():
        # Model still loading in background — skip vector search, use FTS only
        return None
    try:
        return db.embed_text(text)
    except Exception:
        return None


# ── JSON fallback (backward compat when kg.db missing) ─────

def _load_graph_json():
    """Fallback to JSON files if SQLite DB doesn't exist."""
    nodes_file = GRAPH_DIR / "nodes.json"
    edges_file = GRAPH_DIR / "edges.json"
    try:
        nodes = json.loads(nodes_file.read_text()) if nodes_file.exists() else []
    except (json.JSONDecodeError, OSError):
        nodes = []
    try:
        edges = json.loads(edges_file.read_text()) if edges_file.exists() else []
    except (json.JSONDecodeError, OSError):
        edges = []
    return nodes, edges


# ── Input validation ───────────────────────────────────────

MAX_QUERY_LEN = 1000
MAX_NAME_LEN = 200


def _validate_input(value: str, label: str, max_len: int = MAX_QUERY_LEN) -> str | None:
    """Return error JSON string if input is invalid, else None."""
    if not value or not value.strip():
        return json.dumps({"error": f"{label} is required"})
    if len(value) > max_len:
        return json.dumps({"error": f"{label} too long (max {max_len} chars)"})
    return None


# ── Tool handlers ──────────────────────────────────────────

def search_entities(query: str, entity_type: str = "") -> str:
    if err := _validate_input(query, "query"):
        return err
    conn = _get_conn()
    if conn is None:
        # JSON fallback
        nodes, _ = _load_graph_json()
        q = query.lower()
        results = []
        for n in nodes:
            if entity_type and n.get("type", "").lower() != entity_type.lower():
                continue
            score = 0
            if q in n["label"].lower(): score += 3
            if q in n.get("description", "").lower(): score += 1
            if q == n["label"].lower(): score += 5
            if score > 0: results.append((score, n))
        results.sort(key=lambda x: -x[0])
        return json.dumps([r[1] for r in results[:10]], indent=2, ensure_ascii=False)

    embedding = _get_embedding(query)
    results = db.search_hybrid(conn, query, embedding, entity_type, limit=10)
    return json.dumps(results, indent=2, ensure_ascii=False)


def get_neighbors(entity_name: str, max_depth: int = 1) -> str:
    if err := _validate_input(entity_name, "entity_name", MAX_NAME_LEN):
        return err
    try:
        max_depth = min(max(1, int(max_depth)), 3)  # Clamp 1-3
    except (TypeError, ValueError):
        max_depth = 1
    conn = _get_conn()
    if conn is None:
        # JSON fallback
        from collections import deque
        nodes, edges = _load_graph_json()
        node_map = {n["id"]: n for n in nodes}
        name_norm = entity_name.strip().lower().replace("_", " ").replace("-", " ")
        visited = set()
        seen_edges = set()
        queue = deque([(name_norm, 0)])
        visited.add(name_norm)
        result_nodes, result_edges = [], []
        while queue:
            current, depth = queue.popleft()
            if current in node_map: result_nodes.append(node_map[current])
            if depth >= max_depth: continue
            for e in edges:
                neighbor = None
                if e["source"] == current: neighbor = e["target"]
                elif e["target"] == current: neighbor = e["source"]
                if neighbor is not None:
                    edge_key = (e["source"], e["target"], e.get("relation", ""))
                    if edge_key not in seen_edges:
                        seen_edges.add(edge_key)
                        result_edges.append(e)
                    if neighbor not in visited:
                        visited.add(neighbor); queue.append((neighbor, depth + 1))
        return json.dumps({"center": entity_name, "nodes": result_nodes,
                           "edges": result_edges, "depth": max_depth}, indent=2, ensure_ascii=False)

    result = db.get_neighbors(conn, entity_name, max_depth)
    return json.dumps(result, indent=2, ensure_ascii=False)


def find_path(entity_a: str, entity_b: str) -> str:
    if err := _validate_input(entity_a, "entity_a", MAX_NAME_LEN):
        return err
    if err := _validate_input(entity_b, "entity_b", MAX_NAME_LEN):
        return err
    conn = _get_conn()
    if conn is None:
        # JSON fallback
        from collections import deque
        nodes, edges = _load_graph_json()
        node_map = {n["id"]: n for n in nodes}
        a = entity_a.strip().lower().replace("_", " ").replace("-", " ")
        b = entity_b.strip().lower().replace("_", " ").replace("-", " ")
        adj = defaultdict(list); edge_map = {}
        for e in edges:
            adj[e["source"]].append(e["target"]); adj[e["target"]].append(e["source"])
            edge_map.setdefault((e["source"], e["target"]), e)
            edge_map.setdefault((e["target"], e["source"]), e)
        visited = {a}; queue = deque([(a, [a])])
        while queue:
            current, path = queue.popleft()
            if current == b:
                steps = []
                for i in range(len(path) - 1):
                    edge = edge_map.get((path[i], path[i+1])) or edge_map.get((path[i+1], path[i]))
                    src_label = node_map.get(path[i], {}).get("label", path[i])
                    tgt_label = node_map.get(path[i+1], {}).get("label", path[i+1])
                    rel = edge.get("relation", "?") if edge else "?"
                    steps.append(f"{src_label} --[{rel}]--> {tgt_label}")
                return json.dumps({"found": True, "path_length": len(path) - 1, "path": steps}, indent=2, ensure_ascii=False)
            for neighbor in adj[current]:
                if neighbor not in visited: visited.add(neighbor); queue.append((neighbor, path + [neighbor]))
        return json.dumps({"found": False, "message": f"No path between '{entity_a}' and '{entity_b}'"})

    result = db.find_path(conn, entity_a, entity_b)
    return json.dumps(result, indent=2, ensure_ascii=False)


def explain_concept(entity_name: str) -> str:
    if err := _validate_input(entity_name, "entity_name", MAX_NAME_LEN):
        return err
    conn = _get_conn()
    if conn is None:
        # JSON fallback
        nodes, edges = _load_graph_json()
        node_map = {n["id"]: n for n in nodes}
        name_norm = entity_name.strip().lower().replace("_", " ").replace("-", " ")
        entity = node_map.get(name_norm)
        if not entity:
            for nid, n in node_map.items():
                if name_norm in nid or name_norm in n["label"].lower():
                    entity = n; name_norm = nid; break
        if not entity:
            return json.dumps({"error": f"Entity '{entity_name}' not found"})
        incoming, outgoing = [], []
        for e in edges:
            if e["source"] == name_norm:
                tgt = node_map.get(e["target"], {})
                outgoing.append({"relation": e["relation"], "target": tgt.get("label", e["target"]),
                                 "target_type": tgt.get("type", ""), "description": e.get("description", "")})
            elif e["target"] == name_norm:
                src = node_map.get(e["source"], {})
                incoming.append({"relation": e["relation"], "source": src.get("label", e["source"]),
                                 "source_type": src.get("type", ""), "description": e.get("description", "")})
        return json.dumps({"entity": entity, "incoming_relationships": incoming,
                           "outgoing_relationships": outgoing, "total_connections": len(incoming) + len(outgoing)},
                          indent=2, ensure_ascii=False)

    result = db.explain_concept(conn, entity_name)
    return json.dumps(result, indent=2, ensure_ascii=False)


def list_by_type(entity_type: str) -> str:
    if err := _validate_input(entity_type, "entity_type", MAX_NAME_LEN):
        return err
    conn = _get_conn()
    if conn is None:
        # JSON fallback
        nodes, edges = _load_graph_json()
        t = entity_type.strip().lower()
        matched = [n for n in nodes if n.get("type", "").lower() == t]
        matched.sort(key=lambda n: -n.get("mentions", 0))
        c = defaultdict(int)
        for e in edges: c[e["source"]] += 1; c[e["target"]] += 1
        for n in matched: n["connections"] = c.get(n["id"], 0)
        return json.dumps({"type": entity_type, "count": len(matched), "entities": matched}, indent=2, ensure_ascii=False)

    result = db.list_by_type(conn, entity_type)
    return json.dumps(result, indent=2, ensure_ascii=False)


def query_graph(question: str) -> str:
    if err := _validate_input(question, "question"):
        return err
    conn = _get_conn()
    if conn is None:
        # JSON fallback
        nodes, edges = _load_graph_json()
        node_map = {n["id"]: n for n in nodes}
        words = question.lower().split()
        scored = []
        for n in nodes:
            score = sum(2 for w in words if w in n["label"].lower())
            score += sum(1 for w in words if w in n.get("description", "").lower())
            if score > 0: scored.append((score, n))
        scored.sort(key=lambda x: -x[0])
        top_nodes = [n for _, n in scored[:10]]
        top_ids = {n["id"] for n in top_nodes}
        relevant_edges = [e for e in edges if e["source"] in top_ids or e["target"] in top_ids][:30]
        context_parts = []
        for n in top_nodes:
            context_parts.append(f"[{n['type']}] {n['label']}: {n.get('description', 'N/A')}")
        context_parts.append("")
        for e in relevant_edges:
            src = node_map.get(e["source"], {}).get("label", e["source"])
            tgt = node_map.get(e["target"], {}).get("label", e["target"])
            context_parts.append(f"  {src} --[{e['relation']}]--> {tgt}")
        return json.dumps({"question": question, "relevant_entities": len(top_nodes),
                           "relevant_relationships": len(relevant_edges),
                           "context": "\n".join(context_parts)}, indent=2, ensure_ascii=False)

    embedding = _get_embedding(question)
    result = db.query_graph(conn, question, embedding)
    return json.dumps(result, indent=2, ensure_ascii=False)


def get_stats() -> str:
    conn = _get_conn()
    if conn is None:
        # JSON fallback
        nodes, edges = _load_graph_json()
        type_counts = defaultdict(int)
        for n in nodes: type_counts[n["type"]] += 1
        rel_counts = defaultdict(int)
        for e in edges: rel_counts[e["relation"]] += 1
        c = defaultdict(int)
        for e in edges: c[e["source"]] += 1; c[e["target"]] += 1
        node_map = {n["id"]: n["label"] for n in nodes}
        top_nodes = sorted(c.items(), key=lambda x: -x[1])[:10]
        sources = set()
        for n in nodes:
            for s in n.get("sources", []): sources.add(s)
        return json.dumps({"total_nodes": len(nodes), "total_edges": len(edges),
                           "total_sources": len(sources), "sources": sorted(sources),
                           "entity_types": dict(sorted(type_counts.items(), key=lambda x: -x[1])),
                           "relationship_types": dict(sorted(rel_counts.items(), key=lambda x: -x[1])),
                           "most_connected": [{"name": node_map.get(nid, nid), "connections": cnt} for nid, cnt in top_nodes]},
                          indent=2, ensure_ascii=False)

    result = db.get_stats(conn)
    return json.dumps(result, indent=2, ensure_ascii=False)


# ── Document Retrieval ───────────────────────────────────

import re


def _parse_sections(text: str) -> list[dict]:
    """Parse a document into sections by ## and ### headings."""
    lines = text.split("\n")
    sections = []
    current = {"heading": "(header)", "level": 0, "start": 0, "lines": []}

    for i, line in enumerate(lines):
        m = re.match(r'^(#{2,3})\s+(.+)', line)
        if m:
            # Save previous section
            current["line_count"] = len(current["lines"])
            current["preview"] = " ".join(current["lines"][:3]).strip()[:150]
            sections.append(current)
            # Start new section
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

    # Save last section
    current["line_count"] = len(current["lines"])
    current["preview"] = " ".join(current["lines"][:3]).strip()[:150]
    sections.append(current)

    return sections


def list_sources() -> str:
    """List all available source documents with basic metadata."""
    conn = _get_conn()

    # Try DB first
    if conn:
        try:
            docs = db.list_documents(conn)
            if docs:
                # Batch-load all document content at once (avoids N+1)
                filenames = [d["filename"] for d in docs]
                ph = ",".join("?" * len(filenames))
                content_rows = conn.execute(
                    f"SELECT filename, content FROM documents WHERE filename IN ({ph})",
                    filenames,
                ).fetchall()
                content_map = {r["filename"]: r["content"] for r in content_rows}

                # Cross-reference with KG nodes
                all_nodes = db.get_all_nodes(conn)
                source_nodes = defaultdict(list)
                for n in all_nodes:
                    for s in n.get("sources", []):
                        source_nodes[s].append(n["label"])

                sources = []
                for d in docs:
                    text = content_map.get(d["filename"], "")
                    lines = text.strip().split("\n") if text else []
                    sections = _parse_sections(text) if text else []
                    headings = [s["heading"] for s in sections if s["level"] >= 2]
                    entities = source_nodes.get(d["filename"], [])
                    sources.append({
                        "filename": d["filename"],
                        "size_kb": d.get("size_kb", 0),
                        "total_lines": len(lines),
                        "topic": d.get("topic", ""),
                        "type": d.get("doc_type", ""),
                        "sections": headings,
                        "linked_entities": len(entities),
                        "sample_entities": entities[:5],
                    })
                return json.dumps(sources, indent=2, ensure_ascii=False)
        except Exception:
            pass  # Fall through to file-based approach

    # Fallback to file scan
    if not DOCS_DIR.exists():
        return json.dumps({"error": "No documents directory found"})

    sources = []
    for f in sorted(DOCS_DIR.glob("*.txt")):
        text = f.read_text(encoding="utf-8", errors="replace")
        lines = text.strip().split("\n")
        meta = {}
        for line in lines[:6]:
            if ":" in line and not line.startswith("="):
                key, _, val = line.partition(":")
                meta[key.strip().lower()] = val.strip()
        sections = _parse_sections(text)
        headings = [s["heading"] for s in sections if s["level"] >= 2]
        sources.append({
            "filename": f.name,
            "size_kb": round(f.stat().st_size / 1024, 1),
            "total_lines": len(lines),
            "topic": meta.get("topic", ""),
            "type": meta.get("type", ""),
            "sections": headings,
        })

    if conn:
        all_nodes = db.get_all_nodes(conn)
    else:
        all_nodes, _ = _load_graph_json()

    source_nodes = defaultdict(list)
    for n in all_nodes:
        for s in n.get("sources", []):
            source_nodes[s].append(n["label"])

    for src in sources:
        entities = source_nodes.get(src["filename"], [])
        src["linked_entities"] = len(entities)
        src["sample_entities"] = entities[:5]

    return json.dumps(sources, indent=2, ensure_ascii=False)


def get_source_summary(source_name: str) -> str:
    """Get the outline of a source document — section headings with previews."""
    if err := _validate_input(source_name, "source_name", MAX_NAME_LEN):
        return err
    conn = _get_conn()

    # Try DB first
    if conn:
        try:
            doc = db.get_document(conn, source_name)
            if doc:
                text = doc["content"]
                sections = _parse_sections(text)
                outline = []
                for s in sections:
                    outline.append({
                        "heading": s["heading"],
                        "level": s["level"],
                        "content_lines": s["line_count"],
                        "preview": s["preview"],
                    })
                return json.dumps({
                    "source": doc["filename"],
                    "total_sections": len(outline),
                    "outline": outline,
                    "hint": "Use get_source_section with source and section heading to read full content.",
                }, indent=2, ensure_ascii=False)
        except Exception:
            pass  # Fall through to file-based approach

    # Fallback to file scan
    if not DOCS_DIR.exists():
        return json.dumps({"error": "No documents directory found"})

    match = None
    q = source_name.lower()
    for f in DOCS_DIR.glob("*.txt"):
        if q in f.name.lower() or q in f.stem.lower().replace("-", " ").replace("_", " "):
            match = f
            break

    if not match:
        available = [f.name for f in DOCS_DIR.glob("*.txt")]
        return json.dumps({"error": f"Source '{source_name}' not found", "available": available})

    text = match.read_text(encoding="utf-8", errors="replace")
    sections = _parse_sections(text)

    outline = []
    for s in sections:
        outline.append({
            "heading": s["heading"],
            "level": s["level"],
            "content_lines": s["line_count"],
            "preview": s["preview"],
        })

    return json.dumps({
        "source": match.name,
        "total_sections": len(outline),
        "outline": outline,
        "hint": "Use get_source_section with source and section heading to read full content.",
    }, indent=2, ensure_ascii=False)


def get_source_section(source_name: str, section: str) -> str:
    """Get the full content of a specific section from a source document."""
    if err := _validate_input(source_name, "source_name", MAX_NAME_LEN):
        return err
    if err := _validate_input(section, "section", MAX_NAME_LEN):
        return err
    conn = _get_conn()

    # Try DB first
    if conn:
        try:
            result = db.get_document_section(conn, source_name, section)
            if result is not None:
                # DB found the document — return result (success or section-not-found error)
                return json.dumps(result, indent=2, ensure_ascii=False)
            # result is None means doc not found in DB — fall through to file scan
        except Exception:
            pass  # Fall through to file-based approach

    # Fallback to file scan
    if not DOCS_DIR.exists():
        return json.dumps({"error": "No documents directory found"})

    match = None
    q = source_name.lower()
    for f in DOCS_DIR.glob("*.txt"):
        if q in f.name.lower() or q in f.stem.lower().replace("-", " ").replace("_", " "):
            match = f
            break

    if not match:
        available = [f.name for f in DOCS_DIR.glob("*.txt")]
        return json.dumps({"error": f"Source '{source_name}' not found", "available": available})

    text = match.read_text(encoding="utf-8", errors="replace")
    lines = text.split("\n")
    sections = _parse_sections(text)

    sq = section.lower().strip()
    target = None
    for s in sections:
        if s["level"] >= 2 and sq in s["heading"].lower():
            target = s
            break

    if not target:
        available = [s["heading"] for s in sections if s["level"] >= 2]
        return json.dumps({"error": f"Section '{section}' not found", "available_sections": available})

    start = target["start"]
    end = len(lines)
    for s in sections:
        if s["start"] > start and s["level"] <= target["level"]:
            end = s["start"]
            break

    content = "\n".join(lines[start:end]).strip()

    return json.dumps({
        "source": match.name,
        "section": target["heading"],
        "content": content,
        "char_count": len(content),
    }, indent=2, ensure_ascii=False)


def search_sources(query: str) -> str:
    """FTS5 search across all document content."""
    if err := _validate_input(query, "query"):
        return err
    conn = _get_conn()
    if conn is None:
        # Fallback: grep through files
        if not DOCS_DIR.exists():
            return json.dumps({"error": "No documents directory and no database"})
        q = query.lower()
        results = []
        for f in sorted(DOCS_DIR.glob("*.txt")):
            text = f.read_text(encoding="utf-8", errors="replace")
            if q in text.lower():
                # Find first matching line for snippet
                for line in text.split("\n"):
                    if q in line.lower():
                        results.append({
                            "filename": f.name,
                            "snippet": line.strip()[:200],
                        })
                        break
        return json.dumps({"query": query, "results": results[:10],
                           "total": len(results)}, indent=2, ensure_ascii=False)

    results = db.search_documents(conn, query, limit=10)
    return json.dumps({
        "query": query,
        "results": results,
        "total": len(results),
    }, indent=2, ensure_ascii=False)


# ── MCP Protocol ─────────────────────────────────────────

TOOLS = [
    {
        "name": "search_entities",
        "description": "Search entities by name or type. Use ONLY if `query_graph` didn't find what you need. Returns up to 10 matching entities. Do NOT repeat with similar queries.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query (name, keyword, or description fragment)"},
                "entity_type": {"type": "string", "description": "Filter by type: Concept, Method, Technology, Pattern, Function, Type, Package, Interface, Struct, Endpoint, etc.", "default": ""},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_neighbors",
        "description": "Get entities connected to a specific entity (1-hop). Use ONLY when you already know an exact entity name and need to see its connections.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "entity_name": {"type": "string", "description": "Name of the entity"},
                "max_depth": {"type": "integer", "description": "How many hops to traverse (1=direct, 2=2-hop)", "default": 1},
            },
            "required": ["entity_name"],
        },
    },
    {
        "name": "find_path",
        "description": "Find shortest path between two entities. Use ONLY when explicitly asked how two specific concepts connect.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "entity_a": {"type": "string", "description": "Starting entity name"},
                "entity_b": {"type": "string", "description": "Target entity name"},
            },
            "required": ["entity_a", "entity_b"],
        },
    },
    {
        "name": "explain_concept",
        "description": "Deep-dive into ONE specific entity: description, type, and all relationships. Use after `query_graph` when you need more detail on a specific concept.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "entity_name": {"type": "string", "description": "Name of the entity to explain"},
            },
            "required": ["entity_name"],
        },
    },
    {
        "name": "list_by_type",
        "description": "List all entities of a given type (e.g., all Packages, all Patterns). Use ONLY when asked to enumerate or browse a category.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "entity_type": {"type": "string", "description": "Entity type: Concept, Method, Technology, Pattern, Function, Type, Package, Interface, Struct, Endpoint, Middleware, etc."},
            },
            "required": ["entity_type"],
        },
    },
    {
        "name": "query_graph",
        "description": "PRIMARY TOOL — Start here. Answer a natural language question using the knowledge graph. Returns relevant entities, relationships, and context in one call. Usually sufficient on its own — do NOT call other tools unless this returns no results.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Natural language question about the knowledge domain"},
            },
            "required": ["question"],
        },
    },
    {
        "name": "get_stats",
        "description": "Get graph statistics (node/edge counts, types). Use ONLY when asked about the graph itself, not for answering domain questions.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "list_sources",
        "description": "List all source documents in the knowledge base. Use when asked what topics are covered or to browse available sources.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_source_summary",
        "description": "Get the outline of a source document — all section headings with line counts and short previews. Use this to decide which section to read in full. Supports fuzzy matching on source name.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_name": {"type": "string", "description": "Source document filename or keyword (e.g. 'bank-reconcile' or full filename)"},
            },
            "required": ["source_name"],
        },
    },
    {
        "name": "get_source_section",
        "description": "Read the full content of a specific section from a source document. Use get_source_summary first to see available sections, then request the one you need. This provides the detailed context that KG entity descriptions summarize.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_name": {"type": "string", "description": "Source document filename or keyword"},
                "section": {"type": "string", "description": "Section heading to retrieve (fuzzy match, e.g. 'matching engine' or 'AI/ML trends')"},
            },
            "required": ["source_name", "section"],
        },
    },
    {
        "name": "search_sources",
        "description": "Full-text search across source documents. Use ONLY when you need to find specific code examples or detailed text that KG entities don't cover.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query (keywords or phrases to find in document content)"},
            },
            "required": ["query"],
        },
    },
]


def handle_request(req):
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}

    method = req.get("method")
    params = req.get("params", {})
    if not isinstance(params, dict):
        params = {}
    req_id = req.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0", "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "zynapse-kg", "version": "3.0.0"},
                "instructions": (
                    "You are connected to a knowledge graph with technical concepts, tools, and their relationships. "
                    "WORKFLOW: 1) Start with `query_graph` for natural language questions — it returns entities + relationships in one call. "
                    "2) Use `explain_concept` only if you need deeper detail on ONE specific entity. "
                    "3) Use `search_entities` only if `query_graph` didn't find what you need. "
                    "IMPORTANT: Usually 1-2 tool calls are enough to answer a question. Do NOT repeat similar searches. "
                    "If a search returns no results, tell the user — do not retry with variations."
                ),
            },
        }
    elif method == "notifications/initialized":
        return None
    # Notifications (no id) must not get a response per JSON-RPC spec
    if req_id is None:
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    elif method == "tools/call":
        tool_name = params.get("name")
        args = params.get("arguments", {})
        if not isinstance(args, dict):
            args = {}

        # Validate required parameters before dispatch
        _required_params = {
            "search_entities": ["query"],
            "get_neighbors": ["entity_name"],
            "find_path": ["entity_a", "entity_b"],
            "explain_concept": ["entity_name"],
            "list_by_type": ["entity_type"],
            "query_graph": ["question"],
            "get_source_summary": ["source_name"],
            "get_source_section": ["source_name", "section"],
            "search_sources": ["query"],
        }
        if tool_name in _required_params:
            for p in _required_params[tool_name]:
                if p not in args:
                    return {
                        "jsonrpc": "2.0", "id": req_id,
                        "result": {"content": [{"type": "text",
                                    "text": json.dumps({"error": f"Missing required parameter: {p}"})}],
                                   "isError": True},
                    }

        try:
            dispatch = {
                "search_entities": lambda: search_entities(args["query"], args.get("entity_type", "")),
                "get_neighbors": lambda: get_neighbors(args["entity_name"], args.get("max_depth", 1)),
                "find_path": lambda: find_path(args["entity_a"], args["entity_b"]),
                "explain_concept": lambda: explain_concept(args["entity_name"]),
                "list_by_type": lambda: list_by_type(args["entity_type"]),
                "query_graph": lambda: query_graph(args["question"]),
                "get_stats": lambda: get_stats(),
                "list_sources": lambda: list_sources(),
                "get_source_summary": lambda: get_source_summary(args["source_name"]),
                "get_source_section": lambda: get_source_section(args["source_name"], args["section"]),
                "search_sources": lambda: search_sources(args["query"]),
            }
            result = dispatch.get(tool_name, lambda: json.dumps({"error": f"Unknown: {tool_name}"}))()
            return {
                "jsonrpc": "2.0", "id": req_id,
                "result": {"content": [{"type": "text", "text": result}]},
            }
        except Exception as e:
            import sys as _sys
            print(f"Tool error: {e}", file=_sys.stderr)
            return {
                "jsonrpc": "2.0", "id": req_id,
                "result": {"content": [{"type": "text", "text": "Internal error processing request"}], "isError": True},
            }

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Not found: {method}"}}


# ── HTTP/SSE Transport ──────────────────────────────────

def run_http_server(host="127.0.0.1", port=3100):
    """Run MCP server over HTTP with SSE transport for remote access."""
    import http.server
    import urllib.parse
    import uuid
    import queue as queue_mod
    import threading

    sessions = {}  # session_id -> Queue
    sessions_lock = threading.Lock()
    SSE_MAX_LIFETIME = 3600  # Max 1 hour per SSE session

    class MCPHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            sys.stderr.write(f"[HTTP] {self.address_string()} {format % args}\n")
            sys.stderr.flush()

        _ALLOWED_ORIGINS = {
            f"http://localhost:{port}", f"http://127.0.0.1:{port}",
            "http://localhost:8765", "http://127.0.0.1:8765",
        }

        def _cors_headers(self):
            origin = self.headers.get("Origin", "")
            if origin in self._ALLOWED_ORIGINS:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors_headers()
            self.end_headers()

        def do_GET(self):
            if self.path == "/sse":
                session_id = str(uuid.uuid4())
                q = queue_mod.Queue()
                with sessions_lock:
                    sessions[session_id] = q

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self._cors_headers()
                self.end_headers()

                # Send endpoint event — tells client where to POST
                endpoint = f"/messages?session={session_id}"
                self.wfile.write(f"event: endpoint\ndata: {endpoint}\n\n".encode())
                self.wfile.flush()
                sys.stderr.write(f"[SSE] Session {session_id[:8]}... connected\n")
                sys.stderr.flush()

                # Keep connection open, relay responses as SSE events
                import time as _time
                session_start = _time.monotonic()
                try:
                    while True:
                        if _time.monotonic() - session_start > SSE_MAX_LIFETIME:
                            sys.stderr.write(f"[SSE] Session {session_id[:8]}... max lifetime reached\n")
                            sys.stderr.flush()
                            break
                        try:
                            msg = q.get(timeout=30)
                            if msg is None:
                                break
                            data = json.dumps(msg)
                            self.wfile.write(f"event: message\ndata: {data}\n\n".encode())
                            self.wfile.flush()
                        except queue_mod.Empty:
                            # Keepalive comment to prevent timeout
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    with sessions_lock:
                        sessions.pop(session_id, None)
                    sys.stderr.write(f"[SSE] Session {session_id[:8]}... disconnected\n")
                    sys.stderr.flush()

            elif self.path == "/health":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._cors_headers()
                self.end_headers()
                conn = _get_conn()
                if conn:
                    stats = db.get_stats(conn)
                    body = json.dumps({
                        "status": "ok",
                        "nodes": stats["total_nodes"],
                        "edges": stats["total_edges"],
                        "sessions": len(sessions),
                        "backend": "sqlite",
                    })
                else:
                    nodes, edges = _load_graph_json()
                    body = json.dumps({
                        "status": "ok",
                        "nodes": len(nodes),
                        "edges": len(edges),
                        "sessions": len(sessions),
                        "backend": "json",
                    })
                self.wfile.write(body.encode())

            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/messages":
                params = urllib.parse.parse_qs(parsed.query)
                session_id = params.get("session", [None])[0]

                with sessions_lock:
                    has_session = session_id and session_id in sessions
                if not has_session:
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self._cors_headers()
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": "Invalid or missing session. Connect to /sse first."}).encode())
                    return

                try:
                    content_len = int(self.headers.get("Content-Length", 0))
                except (TypeError, ValueError):
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self._cors_headers()
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": "Invalid Content-Length"}).encode())
                    return
                if content_len > 10 * 1024 * 1024:  # 10MB max
                    self.send_response(413)
                    self.send_header("Content-Type", "application/json")
                    self._cors_headers()
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": "Request body too large"}).encode())
                    return
                body = self.rfile.read(content_len)

                try:
                    req = json.loads(body)
                    response = handle_request(req)

                    if response:
                        with sessions_lock:
                            q = sessions.get(session_id)
                        if q is not None:
                            q.put(response)

                    self.send_response(202)
                    self._cors_headers()
                    self.end_headers()
                except Exception as e:
                    sys.stderr.write(f"[POST] Error: {e}\n")
                    sys.stderr.flush()
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self._cors_headers()
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": "Invalid request"}).encode())
            else:
                self.send_response(404)
                self.end_headers()

    class QuietThreadingServer(http.server.ThreadingHTTPServer):
        """Suppress noisy ConnectionResetError from SSE client disconnects."""
        def handle_error(self, request, client_address):
            exc = sys.exc_info()[1]
            if isinstance(exc, ConnectionResetError):
                return  # Expected when SSE clients disconnect
            super().handle_error(request, client_address)

    server = QuietThreadingServer((host, port), MCPHandler)
    backend = "SQLite" if db.db_exists() else "JSON"
    sys.stderr.write(f"🌐 Zynapse-KG MCP Server v3.0 (HTTP/SSE) [{backend}]\n")
    sys.stderr.write(f"   Listening: http://{host}:{port}\n")
    sys.stderr.write(f"   SSE endpoint: http://{host}:{port}/sse\n")
    sys.stderr.write(f"   Health check: http://{host}:{port}/health\n")
    sys.stderr.write(f"   Graph: {GRAPH_DIR}\n")
    sys.stderr.write(f"   Tools: {len(TOOLS)}\n")
    sys.stderr.flush()

    # Pre-load embedding model in background so first query isn't slow
    db.warmup_model()
    sys.stderr.write("   Embedding model: warming up in background...\n")
    sys.stderr.flush()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("\nShutting down...\n")
        server.shutdown()


# ── Stdio Transport ─────────────────────────────────────

def run_stdio_server():
    """Run MCP server over stdio (default, for local use)."""
    backend = "SQLite" if db.db_exists() else "JSON"
    sys.stderr.write(f"🧠 Zynapse-KG MCP Server v3.0 (stdio) [{backend}]\n")
    sys.stderr.write(f"   Graph: {GRAPH_DIR}\n")
    sys.stderr.write(f"   Tools: {len(TOOLS)}\n")
    sys.stderr.flush()

    # Pre-load embedding model in background
    db.warmup_model()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            err_resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            sys.stdout.write(json.dumps(err_resp) + "\n")
            sys.stdout.flush()
            continue
        try:
            response = handle_request(req)
            if response:
                sys.stdout.write(json.dumps(response) + "\n")
                sys.stdout.flush()
        except Exception as e:
            sys.stderr.write(f"Error: {e}\n")
            sys.stderr.flush()
            try:
                err_id = req.get("id") if isinstance(req, dict) else None
                err_resp = {"jsonrpc": "2.0", "id": err_id, "error": {"code": -32603, "message": "Internal error"}}
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()
            except Exception:
                pass


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Zynapse-KG MCP Server")
    parser.add_argument("--http", action="store_true", help="Run as HTTP/SSE server (for remote access)")
    parser.add_argument("--host", default="0.0.0.0", help="HTTP host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=3100, help="HTTP port (default: 3100)")
    args = parser.parse_args()

    if args.http:
        run_http_server(args.host, args.port)
    else:
        run_stdio_server()


if __name__ == "__main__":
    main()
