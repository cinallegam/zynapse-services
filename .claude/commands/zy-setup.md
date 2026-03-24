---
description: Setup Zynapse-KG — check dependencies, show all commands
---

Initialize Zynapse-KG and verify dependencies.

Steps:
1. Create directories:
   ```bash
   mkdir -p data/documents data/extractions data/graph data/repos
   ```

2. Check:
   - `python3 --version`
   - `git --version`
   - `./scripts/gemini.sh check` (optional)

3. Show all commands:

```
INGEST — bring content in
  /zy-ingest:url <url>            Fetch web page
  /zy-ingest:github <repo>        Clone & analyze GitHub repo
  /zy-ingest:video <url>          Gemini watches video
  /zy-ingest:pdf <file>           Gemini reads PDF
  /zy-ingest:image <file>         Gemini describes image
  /zy-ingest:file <path>          Copy local file

RESEARCH — search & learn
  /zy-research <topic>            Web research → compile findings → KG
  /zy-compare <A> vs <B>          Compare technologies/approaches → KG
  /zy-learn <topic>               Deep learn: web + repos + videos → KG

PROCESS — build knowledge graph
  /zy-extract [file]              Extract KG from documents
  /zy-analyze [repo]              Deep code analysis (read repo directly)
  /zy-build                       Merge into unified graph

VIEW — explore knowledge
  /zy-serve [--port 8765]         Graph visualization web UI
  /zy-query <question>            Search the graph
  /zy-graph-stats                       Graph statistics

UTILITY
  /zy-pipeline <source>           Auto: detect → ingest → extract
  /zy-gemini:ask <prompt>         Ask Gemini directly
  /zy-gemini:check                Verify Gemini CLI
  /zy-clear-data                       Reset all data

MCP — use knowledge in other projects
  python3 mcp-knowledge/server.py
  Tools: search_entities, get_neighbors, find_path,
         explain_concept, list_by_type, query_graph, get_stats,
         list_sources, get_source_summary, get_source_section, search_sources
```
