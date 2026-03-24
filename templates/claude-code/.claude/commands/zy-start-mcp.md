---
description: Start the Zynapse-KG MCP server for AI tool integration
argument-hint: "[--http --port 3100]"
---

Start the MCP server so AI tools (Claude Code, Gemini CLI, Codex) can query the knowledge graph.

## Modes

**Default (stdio)** — for local AI tools via `.mcp.json`:
```
python3 mcp-knowledge/server.py $ARGUMENTS
```

**HTTP/SSE** — for remote access or multiple clients:
```
python3 mcp-knowledge/server.py --http --port 3100 $ARGUMENTS
```

## Instructions

1. If `$ARGUMENTS` contains `--http`, run in HTTP mode. Otherwise run stdio mode.
2. For stdio mode: run `python3 mcp-knowledge/server.py` — this will block and serve requests via stdin/stdout.
3. For HTTP mode: run `python3 mcp-knowledge/server.py --http $ARGUMENTS` — tell the user the SSE endpoint URL.
4. Tell the user which tools are available (search_entities, get_neighbors, find_path, explain_concept, list_by_type, query_graph, get_stats, list_sources, get_source_summary, get_source_section, search_sources).
5. If no graph data exists yet, suggest: "Run `/zy-build` first to build the knowledge graph."

## Quick setup for other projects

Tell the user they can add this to any project's `.mcp.json`:
```json
{
  "mcpServers": {
    "zynapse-kg": {
      "command": "python3",
      "args": ["$PROJECT_ROOT/mcp-knowledge/server.py"]
    }
  }
}
```

Or run `./mcp.sh` for standalone usage.
