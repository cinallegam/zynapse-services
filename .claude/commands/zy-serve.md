---
description: Start the Zynapse-KG web UI for graph visualization
argument-hint: "[--port 8765]"
---

Start the web server to visualize the knowledge graph.

Run: `python3 scripts/serve.py $ARGUMENTS`

The graph UI will be available at http://localhost:8765 (or custom port if specified).
Tell the user to open that URL in their browser.

For MCP server (AI tool integration) instead, suggest: `/zy-start-mcp` or `./mcp.sh`
