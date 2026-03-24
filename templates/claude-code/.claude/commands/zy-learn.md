---
description: Learn a topic — research, find repos/tutorials/docs, build comprehensive KG
argument-hint: <topic>
---

Deep-learn the topic: `$ARGUMENTS`

This is an enhanced research workflow that combines multiple source types into a comprehensive knowledge graph.

## Step 0: Detect Execution Mode

Determine the execution mode:
1. If env var `ZYNAPSE_KG_MODE` is set, use that value (`single` or `subagent`)
2. Otherwise, read `data/.zynapse-kg-setup.json` and use the `execution_mode` field
3. If neither exists, default to `single`

Store the result as EXEC_MODE for the rest of this workflow.

## Workflow

### Step 1: Web Research
Search the web for:
- Official documentation and guides
- Tutorial articles and how-to guides
- Architecture explanations
- Best practices and common patterns
- Common pitfalls and gotchas

Save findings to `data/documents/learn__<slug>__research.txt`

Also identify:
- Top 2-3 GitHub repos related to the topic (for Step 2)
- Top 1-2 YouTube videos/talks on the topic (for Step 4)

### Steps 2+3+4: Source Gathering

#### If EXEC_MODE is `single`:

**Step 2: Clone Key GitHub Repos** — for each of the top 2-3 repos:
```bash
./scripts/github_ingest.sh <owner/repo>
```

**Step 3: Gemini Deep Dive**
```bash
./scripts/gemini.sh ask "Create a comprehensive learning guide for: $ARGUMENTS. Include: prerequisite knowledge, core concepts with explanations, how concepts build on each other, practical examples, common mistakes, and recommended learning path from beginner to advanced."
```
Save to `data/documents/learn__<slug>__gemini.txt`

**Step 4: Video Resources** — for the top 1-2 videos:
```bash
./scripts/gemini.sh video <youtube-url>
```

#### If EXEC_MODE is `subagent`:
Spawn all workers **in parallel in a single response** using the Task tool. Use `subagent_type: "general-purpose"` for each:

**RepoIngester workers** (one per repo, 2-3 workers):
```
You are a RepoIngester for a knowledge graph system.

PROJECT ROOT: <absolute path to project root>
REPO: <owner/repo>

TASK:
1. Run: ./scripts/github_ingest.sh <owner/repo>
2. Verify output files were created in data/documents/

IMPORTANT: Only run the ingest script. Do not modify anything else.
```

**GeminiWorker** (1 worker for deep dive):
```
You are a GeminiWorker for a knowledge graph system.

PROJECT ROOT: <absolute path to project root>
TOPIC: $ARGUMENTS
OUTPUT FILE: data/documents/learn__<slug>__gemini.txt

TASK:
1. Run this command:
   ./scripts/gemini.sh ask "Create a comprehensive learning guide for: $ARGUMENTS. Include: prerequisite knowledge, core concepts with explanations, how concepts build on each other, practical examples, common mistakes, and recommended learning path from beginner to advanced."
2. Save the output to OUTPUT FILE

IMPORTANT: Write ONLY to the specified OUTPUT FILE. Do not modify anything else.
```

**GeminiWorker for videos** (one per video, 1-2 workers):
```
You are a GeminiWorker for a knowledge graph system.

PROJECT ROOT: <absolute path to project root>
VIDEO URL: <youtube-url>

TASK:
1. Run: ./scripts/gemini.sh video <youtube-url>
2. Verify output file was created in data/documents/

IMPORTANT: Only run the video ingest command. Do not modify anything else.
```

After all workers complete, verify output files exist. If any worker failed, fall back to doing that step sequentially (single mode).

### Step 5: Extract All
Run `/zy-extract` to process all collected documents.

### Step 6: Report
Show:
- Total sources ingested (web, repos, videos)
- Entity/relationship counts by type
- Top 10 most connected concepts (these are the core concepts to learn)
- Suggest a learning order based on dependency relationships

Suggest: "Run `/zy-serve` to explore the knowledge graph visually"
