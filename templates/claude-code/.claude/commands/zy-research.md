---
description: Research a topic from the web, compile findings, and build KG
argument-hint: <topic>
---

Research the topic: `$ARGUMENTS`

## Step 0: Detect Execution Mode

Determine the execution mode:
1. If env var `ZYNAPSE_KG_MODE` is set, use that value (`single` or `subagent`)
2. Otherwise, read `data/.zynapse-kg-setup.json` and use the `execution_mode` field
3. If neither exists, default to `single`

Store the result as EXEC_MODE for the rest of this workflow.

## Workflow

### Phase 1: Research Plan
Before searching, create a research plan:
1. Break the topic into 3-5 specific sub-questions
2. Identify what types of sources would be most valuable (docs, papers, repos, tutorials, etc.)

Store the sub-questions as Q1, Q2, Q3, etc. for use in Phase 2.

### Phase 2: Web Research

#### If EXEC_MODE is `single`:
For each sub-question sequentially:
1. Search the web for relevant information
2. Read the most authoritative sources (official docs, papers, reputable blogs)
3. Collect key facts, concepts, relationships, and references
4. Save findings to `data/documents/research__<topic-slug>__q<N>.txt`

#### If EXEC_MODE is `subagent`:
Spawn all WebResearcher workers **in parallel in a single response** using the Task tool:

For each sub-question Q<N>, spawn one worker with `subagent_type: "general-purpose"`:

```
You are a WebResearcher for a knowledge graph system.

PROJECT ROOT: <absolute path to project root>
TOPIC: <the main topic>
SUB-QUESTION: <the specific sub-question>
OUTPUT FILE: data/documents/research__<topic-slug>__q<N>.txt

TASK:
1. Search the web for information answering this sub-question
2. Read the most authoritative sources (official docs, papers, reputable blogs)
3. Collect key facts, concepts, relationships, and references
4. Write a comprehensive research document to OUTPUT FILE with this structure:
   SOURCE: web research
   TYPE: research sub-question
   TOPIC: <topic>
   SUB-QUESTION: <sub-question>
   PROCESSED: <datetime>
   ============================================================
   <detailed findings with facts, concepts, relationships, references>

IMPORTANT: Write ONLY to the specified OUTPUT FILE. Do not modify anything else.
```

After all workers complete, verify each output file exists. If any worker failed, fall back to doing that sub-question sequentially (single mode).

### Phase 3: Gemini Deep Research (optional but recommended)

#### If EXEC_MODE is `single`:
Run Gemini CLI for a complementary perspective:
```bash
./scripts/gemini.sh ask "Research the following topic in depth. Cover: key concepts, how they relate, current state of the art, important tools/frameworks, trade-offs, and best practices. Topic: $ARGUMENTS"
```
Save Gemini's output to `data/documents/research__<topic-slug>__gemini.txt`

#### If EXEC_MODE is `subagent`:
If Gemini was not already covered in Phase 2 workers, spawn a GeminiWorker with `subagent_type: "general-purpose"`:

```
You are a GeminiWorker for a knowledge graph system.

PROJECT ROOT: <absolute path to project root>
TOPIC: $ARGUMENTS
OUTPUT FILE: data/documents/research__<topic-slug>__gemini.txt

TASK:
1. Run this command:
   ./scripts/gemini.sh ask "Research the following topic in depth. Cover: key concepts, how they relate, current state of the art, important tools/frameworks, trade-offs, and best practices. Topic: $ARGUMENTS"
2. Save the output to OUTPUT FILE

IMPORTANT: Write ONLY to the specified OUTPUT FILE. Do not modify anything else.
```

Note: In subagent mode, the GeminiWorker can be spawned in parallel alongside the Phase 2 WebResearcher workers (all in the same response).

### Phase 4: Compile Research Document
Combine all sub-question findings into a single comprehensive research document.
Save to `data/documents/research__<topic-slug>.txt` with this structure:

```
SOURCE: web research
TYPE: research compilation
TOPIC: <the topic>
PROCESSED: <datetime>
============================================================

## OVERVIEW
Brief summary of the topic (2-3 paragraphs)

## KEY CONCEPTS
For each concept:
- Name: ...
- Description: ...
- Why it matters: ...

## KEY RELATIONSHIPS
How concepts connect to each other:
- "A uses B because..."
- "C is an alternative to D, differing in..."
- "E depends on F for..."

## DETAILED FINDINGS

### Sub-topic 1
Detailed notes...

### Sub-topic 2
Detailed notes...

(repeat for each sub-question)

## TOOLS & TECHNOLOGIES
List of specific tools, libraries, frameworks mentioned with brief descriptions

## TRADE-OFFS & COMPARISONS
Key trade-offs, pros/cons, comparison matrices

## BEST PRACTICES
Recommended approaches, patterns, guidelines

## REFERENCES
- [Source Title](URL) — brief note on what it covered
- ...
```

### Phase 5: Extract KG
After saving the research document, run the `/zy-extract` workflow on it.

### Phase 6: Report
- Show how many entities and relationships were extracted
- List the top 5 most connected concepts
- Suggest: "Run `/zy-serve` to visualize" and "Run `/zy-query <topic>` to explore"

## Research Quality Guidelines

- **Prefer primary sources**: official docs, papers, project READMEs over blog aggregators
- **Be specific**: extract concrete facts, not vague summaries
- **Include numbers**: versions, dates, benchmarks, limits when available
- **Capture relationships**: how things connect matters more than isolated facts
- **Note trade-offs**: every technology choice has pros and cons
- **Stay current**: prefer recent sources (last 1-2 years)
- **Cross-reference**: if multiple sources confirm a fact, it's more reliable
