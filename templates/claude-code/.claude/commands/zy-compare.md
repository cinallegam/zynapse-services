---
description: Research and compare multiple technologies, approaches, or tools for KG
argument-hint: <item1> vs <item2> [vs item3...]
---

Research and compare: `$ARGUMENTS`

## Step 0: Detect Execution Mode

Determine the execution mode:
1. If env var `ZYNAPSE_KG_MODE` is set, use that value (`single` or `subagent`)
2. Otherwise, read `data/.zynapse-kg-setup.json` and use the `execution_mode` field
3. If neither exists, default to `single`

Store the result as EXEC_MODE for the rest of this workflow.

## Workflow

1. **Parse items** to compare from `$ARGUMENTS` (split by "vs", "versus", commas, or spaces)

### Steps 2+3: Research Each Item + Gemini Cross-Reference

#### If EXEC_MODE is `single`:

2. **Research each item** sequentially — for each one:
   - Search the web for official docs, benchmarks, and comparisons
   - Note: key features, architecture, use cases, limitations, community size

3. **Gemini cross-reference** (recommended):
   ```bash
   ./scripts/gemini.sh ask "Compare $ARGUMENTS in depth. Cover: architecture differences, performance benchmarks, ecosystem, learning curve, use cases where each excels, and migration considerations."
   ```

#### If EXEC_MODE is `subagent`:
Spawn all workers **in parallel in a single response** using the Task tool. Use `subagent_type: "general-purpose"` for each:

**WebResearcher workers** (one per item being compared):
```
You are a WebResearcher for a knowledge graph system.

PROJECT ROOT: <absolute path to project root>
ITEM: <item name>
COMPARISON CONTEXT: Comparing $ARGUMENTS
OUTPUT FILE: data/documents/research__compare_<slug>__<item-slug>.txt

TASK:
1. Search the web for information about <item name>
2. Focus on: official docs, benchmarks, architecture, use cases, limitations, community size
3. Write findings to OUTPUT FILE with this structure:
   SOURCE: web research
   TYPE: comparison item research
   ITEM: <item name>
   COMPARISON: $ARGUMENTS
   PROCESSED: <datetime>
   ============================================================
   <detailed findings>

IMPORTANT: Write ONLY to the specified OUTPUT FILE. Do not modify anything else.
```

**GeminiWorker** (1 worker for cross-reference):
```
You are a GeminiWorker for a knowledge graph system.

PROJECT ROOT: <absolute path to project root>
TOPIC: $ARGUMENTS
OUTPUT FILE: data/documents/research__compare_<slug>__gemini.txt

TASK:
1. Run this command:
   ./scripts/gemini.sh ask "Compare $ARGUMENTS in depth. Cover: architecture differences, performance benchmarks, ecosystem, learning curve, use cases where each excels, and migration considerations."
2. Save the output to OUTPUT FILE

IMPORTANT: Write ONLY to the specified OUTPUT FILE. Do not modify anything else.
```

After all workers complete, verify each output file exists. If any worker failed, fall back to doing that item sequentially (single mode).

4. **Compile comparison document** → `data/documents/research__compare_<slug>.txt`:

   ```
   SOURCE: web research
   TYPE: comparison research
   TOPIC: <items being compared>
   PROCESSED: <datetime>
   ============================================================

   ## OVERVIEW
   Brief context on why these are compared

   ## COMPARISON MATRIX
   | Criteria | Item A | Item B | Item C |
   |----------|--------|--------|--------|
   | Architecture | ... | ... | ... |
   | Performance | ... | ... | ... |
   | Ecosystem | ... | ... | ... |
   | Learning Curve | ... | ... | ... |
   | Use Case | ... | ... | ... |

   ## DETAILED ANALYSIS

   ### Item A
   Architecture, strengths, weaknesses, best for...

   ### Item B
   Architecture, strengths, weaknesses, best for...

   ## KEY RELATIONSHIPS
   - "A is alternative to B"
   - "A uses same protocol as B"
   - "C extends approach of A"

   ## RECOMMENDATIONS
   - Use A when...
   - Use B when...
   - Avoid X when...
   ```

5. **Extract KG** → run `/zy-extract` on the comparison document

6. **Report** — show extracted entities and suggest `/zy-serve`
