---
description: Extract knowledge graph from all documents using Claude Code as the LLM
argument-hint: "[filename]"
---

Extract entities and relationships from documents to build a knowledge graph.

If `$ARGUMENTS` is provided, only process that specific file. Otherwise process ALL `.txt` files in `data/documents/`.

## Step 0: Detect Execution Mode

Determine the execution mode:
1. If env var `ZYNAPSE_KG_MODE` is set, use that value (`single` or `subagent`)
2. Otherwise, read `data/.zynapse-kg-setup.json` and use the `execution_mode` field
3. If neither exists, default to `single`

Store the result as EXEC_MODE for the rest of this workflow.

## Workflow

1. **List documents**: Find all `.txt` files in `data/documents/`
2. **Check existing extractions** (change-aware):
   For each `.txt` file, check if `data/extractions/<filename>.json` already exists:
   - If extraction **does not exist** → needs extraction
   - If extraction exists → compare modification times:
     - If the `.txt` file is **newer** than the `.json` file → content was re-ingested, **re-extract**
     - If the `.json` file is **newer** than the `.txt` file → already extracted, **skip** (report "Skipped: up to date")
3. **Extract from each unprocessed document**:

### If EXEC_MODE is `single`:
For each unprocessed document sequentially:
   a. Read the file content
   b. If content > 50KB, split into ~3000 character chunks with 200 char overlap
   c. For each chunk, extract entities and relationships (see format below)
   d. Merge all chunk extractions into one JSON (deduplicate entities by name)
   e. Save to `data/extractions/<filename>.json`

### If EXEC_MODE is `subagent`:
Spawn one Extractor worker per unprocessed document **in parallel in a single response** using the Task tool. Use `subagent_type: "general-purpose"` for each:

```
You are an Extractor for a knowledge graph system.

PROJECT ROOT: <absolute path to project root>
INPUT FILE: data/documents/<filename>.txt
OUTPUT FILE: data/extractions/<filename>.txt.json

TASK:
1. Read INPUT FILE
2. If content > 50KB, split into ~3000 character chunks with 200 char overlap
3. For each chunk (or the whole file if small), extract entities and relationships following these rules:

ENTITY RULES:
- Extract specific, meaningful entities — not generic words like "code" or "system"
- Each entity needs a clear type and useful description
- 10-30 entities per ~3000 char chunk
- Deduplicate across chunks: same concept = same entity name
- Consistent naming: always "Goroutine" not sometimes "goroutine"
- Types: Concept, Method, Technology, Pattern, Function, Type, Package, Person, Organization, Protocol, Standard

RELATIONSHIP RULES:
- Directional: source → relation → target
- Use specific labels: uses, implements, depends_on, contains, enables, creates, extends, part_of, defines, returns, prevents
- Both source and target must exist as entities
- Avoid generic "related_to" — be specific

4. Merge all chunk extractions into one JSON (deduplicate entities by name)
5. Save to OUTPUT FILE in this exact format:
{
  "source": "<filename>.txt",
  "extracted_at": "<ISO datetime>",
  "entities": [
    {"name": "Entity Name", "type": "Concept", "description": "Clear description (1-2 sentences)"}
  ],
  "relationships": [
    {"source": "Entity A", "target": "Entity B", "relation": "uses", "description": "How they relate (1 sentence)"}
  ]
}

IMPORTANT: Write ONLY to the specified OUTPUT FILE. Do not modify anything else.
```

After all workers complete, verify each output file exists. If any worker failed, fall back to extracting that document sequentially (single mode).

4. **Build graph**: Run `python3 scripts/build_graph.py`
5. **Report**: "Extracted N entities, M relationships from K documents"
6. **Suggest**: "Run `/zy-serve` to view the graph at http://localhost:8765"

## Output Format

Save each extraction as `data/extractions/<filename>.json`:

```json
{
  "source": "filename.txt",
  "extracted_at": "2025-01-01T00:00:00Z",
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

## Extraction Rules

### Entities
- Extract **specific, meaningful** entities — not generic words like "code" or "system"
- Each entity needs a **clear type** and **useful description**
- 10-30 entities per ~3000 char chunk
- Deduplicate across chunks: same concept = same entity name
- Consistent naming: always "Goroutine" not sometimes "goroutine"

### Relationships
- **Directional**: source → relation → target
- Use specific labels: `uses`, `implements`, `depends_on`, `contains`, `enables`, `creates`
- Both source and target must exist as entities
- Avoid generic "related_to" — be specific

### Entity Types
- **Concept**: Design pattern, algorithm, principle, idea
- **Method**: Function, API endpoint, procedure
- **Technology**: Language, framework, database, tool
- **Pattern**: Architecture pattern, design pattern
- **Function**: Specific function or method name
- **Type**: Data type, class, struct, interface
- **Package**: Library, module, package
- **Person**: Individual mentioned by name
- **Organization**: Company, team, group
- **Protocol**: HTTP, gRPC, OIDC, OAuth
- **Standard**: RFC, specification, regulation

### For Video Summaries
Video documents (from Gemini) have structured sections: KEY CONCEPTS, KEY RELATIONSHIPS, etc.
Use these sections directly to guide extraction — they map to the KG format.
