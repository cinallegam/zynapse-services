# Zynapse-KG — Gemini CLI Instructions

Build knowledge graphs from any source. AI-powered domain memory via MCP.

You are working inside the **Zynapse-KG** project. Your primary role is multimedia processing (videos, PDFs, images) and research assistance. Use MCP tools to query the knowledge graph.

## Architecture

```
Source → Ingest → Extract → Build → Serve/Query
```

1. **Ingest**: Fetch content into `data/documents/*.txt`
2. **Extract**: Parse documents → entities + relationships → `data/extractions/*.json`
3. **Build**: Merge extractions → unified graph (`data/graph/nodes.json`, `data/graph/edges.json`)
4. **Serve**: Web UI at localhost:8765 or query via MCP tools

## MCP Tools Available

When Zynapse-KG MCP server is running, you have these tools:

- `search_entities` — Find entities by name, description, or type
- `get_neighbors` — Get connected entities (1-2 hops)
- `find_path` — Find shortest path between two entities
- `explain_concept` — Deep dive into one entity with all relationships
- `list_by_type` — List all entities of a type (Concept, Technology, etc.)
- `query_graph` — Natural language question → relevant context
- `get_stats` — Graph statistics (nodes, edges, types)
- `list_sources` — List all source documents
- `get_source_summary` — Get document outline with section headings
- `get_source_section` — Read full content of a document section

## CLI Commands

```bash
./kg ingest url <url>              # Fetch web page → documents
./kg ingest video <youtube-url>    # You watch video → summary → documents
./kg ingest pdf <file.pdf>         # You read PDF → summary → documents
./kg ingest image <file.png>       # You describe image → documents
./kg ingest file <path>            # Copy local file → documents
./kg ingest github <owner/repo>    # Clone repo → documents
./kg build                         # Merge extractions → unified graph
./kg serve                         # Start web UI (localhost:8765)
./kg query <question>              # Search the graph
./kg stats                         # Show graph statistics
./kg clear                         # Reset all data
```

## Operations

### Extract Knowledge Graph

When asked to extract a KG from documents:

1. Read each `.txt` file in `data/documents/`
2. Skip files that already have `data/extractions/<filename>.json`
3. For each document, extract entities and relationships in this format:

```json
{
  "source": "filename.txt",
  "extracted_at": "2026-01-01T00:00:00Z",
  "entities": [
    {
      "name": "Entity Name",
      "type": "Concept|Method|Technology|Pattern|Function|Type|Package|Person|Organization|Protocol|Standard",
      "description": "Clear description (1-2 sentences)"
    }
  ],
  "relationships": [
    {
      "source": "Entity A",
      "target": "Entity B",
      "relation": "uses|implements|depends_on|extends|contains|related_to|defines|returns|creates|prevents|enables|part_of",
      "description": "How they relate (1 sentence)"
    }
  ]
}
```

4. Save to `data/extractions/<filename>.json`
5. Run `python3 scripts/build_graph.py`

### Research a Topic

When asked to research a topic:

1. Search the web for the topic, gather information from multiple sources
2. Compile findings into a structured document
3. Save to `data/documents/<topic-slug>.txt` with header:
   ```
   SOURCE: web research
   TOPIC: <topic>
   TYPE: research
   ============================================================
   ```
4. Extract entities and relationships (see format above)
5. Save extraction to `data/extractions/<topic-slug>.txt.json`
6. Run `python3 scripts/build_graph.py`

### Learn a Topic (Deep)

When asked to deep-learn a topic:

1. Research the topic from multiple angles (concepts, implementations, comparisons)
2. Find relevant GitHub repos and clone key ones with `./kg ingest github <repo>`
3. Find relevant videos and process them with `./kg ingest video <url>`
4. Compile all findings into documents
5. Extract KG from all documents
6. Build the unified graph

### Watch a Video

When asked to watch/analyze a video:

1. Run `./kg ingest video <url>` (this calls you via scripts/gemini.sh)
2. Provide a comprehensive summary structured as:
   - TITLE, SPEAKERS, KEY CONCEPTS, KEY RELATIONSHIPS, DETAILED NOTES, REFERENCES
3. The summary is saved to `data/documents/` automatically
4. Then extract KG and build graph

### Read a PDF

When asked to read/analyze a PDF:

1. Run `./kg ingest pdf <filepath>` (this calls you via scripts/gemini.sh)
2. Extract all text content, key concepts, and relationships
3. Structure as: TITLE, KEY CONCEPTS, KEY RELATIONSHIPS, DETAILED NOTES
4. The summary is saved to `data/documents/` automatically

### Describe an Image

When asked to analyze an image:

1. Run `./kg ingest image <filepath>` (this calls you via scripts/gemini.sh)
2. Describe everything visible: text, diagrams, architecture, code, charts
3. Extract all information suitable for knowledge graph extraction
