#!/usr/bin/env python3
"""
Merge per-document extraction JSONs into a unified knowledge graph.

Reads:  data/extractions/*.json
Writes: data/graph/nodes.json, edges.json, graph.graphml, kg.db (SQLite)
"""

import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
EXTRACTIONS_DIR = BASE / "data" / "extractions"
DOCUMENTS_DIR = BASE / "data" / "documents"
GRAPH_DIR = BASE / "data" / "graph"


def normalize_name(name: str) -> str:
    """Normalize entity name for deduplication."""
    import unicodedata
    name = unicodedata.normalize("NFC", name)
    return name.strip().lower().replace("_", " ").replace("-", " ")


def merge_extractions():
    """Read all extraction JSONs, deduplicate, merge into unified graph."""
    nodes = {}  # normalized_name → node dict
    edges = []  # list of edge dicts
    edge_set = set()  # (src_norm, tgt_norm, relation) for dedup

    files = sorted(EXTRACTIONS_DIR.glob("*.json"))
    if not files:
        print(f"No extraction files found in {EXTRACTIONS_DIR}")
        return [], []

    print(f"Merging {len(files)} extraction file(s)...")

    for fp in files:
        with open(fp, "r", encoding="utf-8") as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError as e:
                print(f"  WARNING: Skipping malformed JSON: {fp.name} ({e})")
                continue

        source = data.get("source", fp.stem)

        # Process entities
        for ent in data.get("entities", []):
            name = ent.get("name", "").strip()
            if not name:
                continue
            norm = normalize_name(name)

            if norm not in nodes:
                nodes[norm] = {
                    "id": norm,
                    "label": name,
                    "type": ent.get("type", "Concept"),
                    "description": ent.get("description", ""),
                    "sources": [source],
                    "mentions": 1,
                }
            else:
                nodes[norm]["mentions"] += 1
                if source not in nodes[norm]["sources"]:
                    nodes[norm]["sources"].append(source)
                # Keep longer description
                if len(ent.get("description", "")) > len(nodes[norm]["description"]):
                    nodes[norm]["description"] = ent["description"]

        # Process relationships
        for rel in data.get("relationships", []):
            src = normalize_name(rel.get("source", ""))
            tgt = normalize_name(rel.get("target", ""))
            relation = rel.get("relation", "related_to")

            if not src or not tgt:
                continue

            edge_key = (src, tgt, relation)
            if edge_key not in edge_set:
                edge_set.add(edge_key)
                edges.append({
                    "source": src,
                    "target": tgt,
                    "relation": relation,
                    "description": rel.get("description", ""),
                    "doc_source": source,
                })

    # Filter edges to only include known nodes
    valid_edges = [e for e in edges if e["source"] in nodes and e["target"] in nodes]

    print(f"  Nodes: {len(nodes)}")
    print(f"  Edges: {len(valid_edges)} (dropped {len(edges) - len(valid_edges)} orphaned)")

    return list(nodes.values()), valid_edges


def _atomic_json_write(path, data):
    """Write JSON atomically via temp file + os.replace."""
    tmp = path.with_suffix(f".tmp.{os.getpid()}")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(path))
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def write_graph(nodes, edges):
    """Write graph files (atomic writes to prevent corruption)."""
    GRAPH_DIR.mkdir(parents=True, exist_ok=True)

    # nodes.json + edges.json (atomic)
    _atomic_json_write(GRAPH_DIR / "nodes.json", nodes)
    _atomic_json_write(GRAPH_DIR / "edges.json", edges)

    # GraphML (optional — if networkx available)
    try:
        import networkx as nx

        G = nx.DiGraph()
        for n in nodes:
            G.add_node(n["id"], label=n["label"], type=n["type"],
                        description=n["description"], mentions=n["mentions"])
        for e in edges:
            G.add_edge(e["source"], e["target"], relation=e["relation"],
                        description=e["description"])
        tmp_gml = GRAPH_DIR / f"graph.graphml.tmp.{os.getpid()}"
        nx.write_graphml(G, str(tmp_gml))
        os.replace(str(tmp_gml), str(GRAPH_DIR / "graph.graphml"))
        print(f"  GraphML: {GRAPH_DIR / 'graph.graphml'}")
    except ImportError:
        print("  (networkx not installed — skipping GraphML export)")

    print(f"  Written: {GRAPH_DIR / 'nodes.json'}")
    print(f"  Written: {GRAPH_DIR / 'edges.json'}")


def write_sqlite(nodes, edges):
    """Write graph to SQLite with FTS5 index and vector embeddings."""
    from scripts import db

    GRAPH_DIR.mkdir(parents=True, exist_ok=True)
    db_path = GRAPH_DIR / "kg.db"

    # Build into temp file, then atomically replace (PID avoids collision)
    tmp_path = db_path.with_suffix(f".db.tmp.{os.getpid()}")
    if tmp_path.exists():
        tmp_path.unlink()

    conn = db.get_db(tmp_path)
    db.init_schema(conn)

    try:
        # Insert nodes
        for n in nodes:
            sources_str = ",".join(n.get("sources", []))
            metadata = json.dumps({"mentions": n.get("mentions", 1)})
            db.upsert_node(
                conn,
                id=n["id"],
                label=n["label"],
                type=n.get("type", ""),
                description=n.get("description", ""),
                source=sources_str,
                metadata=metadata,
            )

        # Insert edges
        for e in edges:
            metadata = json.dumps({
                "description": e.get("description", ""),
                "doc_source": e.get("doc_source", ""),
            })
            db.upsert_edge(
                conn,
                source=e["source"],
                target=e["target"],
                label=e["relation"],
                weight=1.0,
                metadata=metadata,
            )

        conn.commit()

        # FTS5 index populated by triggers during node insertion
        print(f"  SQLite FTS5 index built (via triggers)")

        # Generate embeddings
        print(f"  Generating embeddings for {len(nodes)} nodes...")
        t0 = time.time()
        try:
            count = db.embed_all_nodes(conn)
            elapsed = time.time() - t0
            print(f"  Embedded {count} nodes in {elapsed:.1f}s")
        except Exception as e:
            print(f"  (embedding skipped: {e})")

        # Import documents and extractions
        doc_count = import_documents(conn)
        ext_count = import_extractions(conn)
        print(f"  Documents imported: {doc_count}")
        print(f"  Extractions imported: {ext_count}")

        # Store metadata
        from datetime import datetime, timezone
        db.set_meta(conn, "version", "1.0")
        db.set_meta(conn, "built_at", datetime.now(timezone.utc).isoformat())
        db.set_meta(conn, "node_count", str(len(nodes)))
        db.set_meta(conn, "edge_count", str(len(edges)))
        db.set_meta(conn, "embedding_model", "all-MiniLM-L6-v2")

        # Checkpoint WAL into main DB before closing, so temp file is self-contained
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()
    except Exception:
        conn.close()
        tmp_path.unlink(missing_ok=True)
        raise

    # Atomic replace — existing MCP connections see old file until next open
    os.replace(str(tmp_path), str(db_path))
    # Clean up WAL/SHM from temp build only (do NOT delete production WAL/SHM —
    # concurrent readers like serve.py / MCP server may be using them)
    for suffix in (f".db.tmp.{os.getpid()}-wal", f".db.tmp.{os.getpid()}-shm"):
        leftover = db_path.with_suffix(suffix)
        if leftover.exists():
            leftover.unlink()
    print(f"  Written: {db_path}")


def import_documents(conn):
    """Import all document .txt files into the documents table."""
    from scripts import db

    if not DOCUMENTS_DIR.exists():
        print("  No documents directory found, skipping document import")
        return 0

    files = sorted(DOCUMENTS_DIR.glob("*.txt"))
    if not files:
        return 0

    count = 0
    for fp in files:
        text = fp.read_text(encoding="utf-8", errors="replace")
        # Parse header metadata (only known keys to avoid false matches)
        _KNOWN_HEADERS = {"source", "type", "topic", "processed", "repo"}
        meta = {}
        for line in text.split("\n")[:6]:
            if line.startswith("="):
                break  # end of header section
            if ":" in line:
                key, _, val = line.partition(":")
                key_lower = key.strip().lower()
                if key_lower in _KNOWN_HEADERS:
                    meta[key_lower] = val.strip()

        db.upsert_document(
            conn,
            filename=fp.name,
            content=text,
            source=meta.get("source", ""),
            doc_type=meta.get("type", ""),
            topic=meta.get("topic", ""),
            processed_at=meta.get("processed", ""),
        )
        count += 1

    conn.commit()
    # document_fts populated by triggers during upsert_document
    return count


def import_extractions(conn):
    """Import all extraction JSON files into the extractions table."""
    from scripts import db

    if not EXTRACTIONS_DIR.exists():
        return 0

    files = sorted(EXTRACTIONS_DIR.glob("*.json"))
    if not files:
        return 0

    count = 0
    for fp in files:
        raw = fp.read_text(encoding="utf-8", errors="replace")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue

        # doc_filename: strip .json suffix to get the source document name
        # e.g. "research__foo__q1.txt.json" → "research__foo__q1.txt"
        doc_filename = fp.name.removesuffix(".json")

        db.upsert_extraction(
            conn,
            filename=fp.name,
            doc_filename=doc_filename,
            source=data.get("source", fp.stem),
            extracted_at=data.get("extracted_at", ""),
            raw_json=raw,
        )
        count += 1

    conn.commit()
    return count


def print_stats(nodes, edges):
    """Print graph statistics."""
    types = defaultdict(int)
    for n in nodes:
        types[n["type"]] += 1

    relations = defaultdict(int)
    for e in edges:
        relations[e["relation"]] += 1

    print("\n📊 Graph Statistics:")
    print(f"  Total nodes: {len(nodes)}")
    print(f"  Total edges: {len(edges)}")
    print(f"\n  Entity types:")
    for t, c in sorted(types.items(), key=lambda x: -x[1]):
        print(f"    {t}: {c}")
    print(f"\n  Relationship types:")
    for r, c in sorted(relations.items(), key=lambda x: -x[1]):
        print(f"    {r}: {c}")


if __name__ == "__main__":
    # Allow importing scripts.db when run from project root
    sys.path.insert(0, str(BASE))

    nodes, edges = merge_extractions()
    if not nodes:
        print("ERROR: No valid entities extracted. Aborting to preserve existing graph.")
        sys.exit(1)
    write_graph(nodes, edges)
    write_sqlite(nodes, edges)
    print_stats(nodes, edges)
    print("\n✅ Graph built! Run: python3 scripts/serve.py")
