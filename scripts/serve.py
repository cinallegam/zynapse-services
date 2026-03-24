#!/usr/bin/env python3
"""
Serve Zynapse-KG web UI + graph data API.

Usage: python3 scripts/serve.py [--port 8765]
Open:  http://localhost:8765
"""

import http.server
import json
import sys
from pathlib import Path
from urllib.parse import urlparse, parse_qs

BASE = Path(__file__).resolve().parent.parent
GRAPH_DIR = BASE / "data" / "graph"
WEB_DIR = BASE / "web"
try:
    PORT = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8765
except (IndexError, ValueError):
    print("Error: --port requires a valid integer (e.g., --port 8765)")
    sys.exit(1)

# Add project root to path for scripts.db import
sys.path.insert(0, str(BASE))
from scripts import db


_conn = None
_conn_mtime = 0.0


def _get_shared_conn():
    """Module-level SQLite connection, auto-refreshed when DB file changes."""
    global _conn, _conn_mtime
    db_path = db.DEFAULT_DB_PATH
    try:
        current_mtime = db_path.stat().st_mtime
    except (FileNotFoundError, OSError):
        if _conn is not None:
            try:
                _conn.close()
            except Exception:
                pass
            _conn = None
            _conn_mtime = 0.0
        return None
    if _conn is None or current_mtime != _conn_mtime:
        if _conn is not None:
            try:
                _conn.close()
            except Exception:
                pass
        _conn = db.get_db()
        _conn_mtime = current_mtime
    return _conn


class KGHandler(http.server.SimpleHTTPRequestHandler):
    """Serve static files from web/ and graph data from /api/."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/api/graph":
            self.serve_graph()
        elif parsed.path == "/api/search":
            params = parse_qs(parsed.query)
            query = params.get("q", [""])[0]
            self.serve_search(query)
        elif parsed.path == "/api/stats":
            self.serve_stats()
        elif parsed.path == "/api/neighbors":
            params = parse_qs(parsed.query)
            node_id = params.get("id", [""])[0]
            self.serve_neighbors(node_id)
        else:
            super().do_GET()

    @staticmethod
    def _allowed_origins():
        return {f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}"}

    def _cors_origin(self):
        origin = self.headers.get("Origin", "")
        if origin in self._allowed_origins():
            return origin
        return ""

    def _send_cors(self):
        origin = self._cors_origin()
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._send_cors()
        self.end_headers()

    def json_response(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self._send_cors()
        self.end_headers()
        self.wfile.write(body)

    def _get_conn(self):
        return _get_shared_conn()

    def _load_graph_json(self):
        nodes_file = GRAPH_DIR / "nodes.json"
        edges_file = GRAPH_DIR / "edges.json"
        nodes = json.loads(nodes_file.read_text()) if nodes_file.exists() else []
        edges = json.loads(edges_file.read_text()) if edges_file.exists() else []
        return nodes, edges

    def serve_graph(self):
        try:
            conn = self._get_conn()
            if conn:
                nodes = db.get_all_nodes(conn)
                edges = db.get_all_edges(conn)
            else:
                nodes, edges = self._load_graph_json()
            self.json_response({"nodes": nodes, "edges": edges})
        except Exception as e:
            import traceback; traceback.print_exc()
            self.json_response({"error": "Internal server error"}, status=500)

    def serve_search(self, query):
        try:
            conn = self._get_conn()
            if conn:
                if not query:
                    self.json_response({"nodes": [], "edges": []})
                    return
                # FTS5 search (no embeddings needed for web UI)
                matched = db.search(conn, query, limit=50)
                matched_ids = {n["id"] for n in matched}
                # Get edges touching matched nodes
                if matched_ids:
                    placeholders = ",".join("?" * len(matched_ids))
                    rows = conn.execute(
                        f"SELECT * FROM edges WHERE source IN ({placeholders}) OR target IN ({placeholders})",
                        list(matched_ids) + list(matched_ids),
                    ).fetchall()
                    matched_edges = [
                        {"source": r["source"], "target": r["target"],
                         "relation": r["label"],
                         "description": db._safe_meta(r["metadata"]).get("description", "")}
                        for r in rows
                    ]
                else:
                    matched_edges = []
            else:
                nodes, edges = self._load_graph_json()
                q = query.lower()
                matched = [n for n in nodes if q and (q in n["label"].lower()
                           or q in n.get("description", "").lower()
                           or q in n.get("type", "").lower())]
                for n in matched:
                    if "sources" not in n:
                        n["sources"] = []
                matched_ids = {n["id"] for n in matched}
                matched_edges = [e for e in edges
                                 if e["source"] in matched_ids or e["target"] in matched_ids]
            self.json_response({"nodes": matched, "edges": matched_edges})
        except Exception as e:
            import traceback; traceback.print_exc()
            self.json_response({"error": "Internal server error"}, status=500)

    def serve_neighbors(self, node_id):
        try:
            conn = self._get_conn()
            if conn:
                result = db.get_neighbors(conn, node_id, max_depth=1)
                self.json_response({"nodes": result["nodes"], "edges": result["edges"]})
            else:
                nodes, edges = self._load_graph_json()
                node_map = {n["id"]: n for n in nodes}
                neighbor_ids = set()
                relevant_edges = []
                for e in edges:
                    if e["source"] == node_id:
                        neighbor_ids.add(e["target"])
                        relevant_edges.append(e)
                    elif e["target"] == node_id:
                        neighbor_ids.add(e["source"])
                        relevant_edges.append(e)
                neighbor_ids.add(node_id)
                neighbor_nodes = [node_map[nid] for nid in neighbor_ids if nid in node_map]
                self.json_response({"nodes": neighbor_nodes, "edges": relevant_edges})
        except Exception as e:
            import traceback; traceback.print_exc()
            self.json_response({"error": "Internal server error"}, status=500)

    def serve_stats(self):
        try:
            conn = self._get_conn()
            if conn:
                stats = db.get_stats(conn)
                self.json_response(stats)
            else:
                nodes, edges = self._load_graph_json()
                from collections import Counter
                type_counts = Counter(n.get("type", "Unknown") for n in nodes)
                rel_counts = Counter(e.get("relation", e.get("label", "unknown")) for e in edges)
                self.json_response({
                    "total_nodes": len(nodes),
                    "total_edges": len(edges),
                    "entity_types": dict(type_counts.most_common()),
                    "relationship_types": dict(rel_counts.most_common()),
                })
        except Exception as e:
            import traceback; traceback.print_exc()
            self.json_response({"error": "Internal server error"}, status=500)

    def log_message(self, format, *args):
        if "/api/" in str(args[0]):
            return
        super().log_message(format, *args)


if __name__ == "__main__":
    backend = "SQLite" if db.db_exists() else "JSON"
    print(f"🌐 Zynapse-KG → http://localhost:{PORT} [{backend}]")
    print(f"   Graph data: {GRAPH_DIR}")
    print(f"   Press Ctrl+C to stop\n")
    server = http.server.HTTPServer(("127.0.0.1", PORT), KGHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n👋 Stopped")
