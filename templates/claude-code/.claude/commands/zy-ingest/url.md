---
description: Fetch a web page and save as document for KG extraction
argument-hint: <url>
---

Fetch the web page at `$ARGUMENTS` and save it as a text document.

Steps:
1. Run: `./kg ingest url $ARGUMENTS`
2. Report the filename and character count
3. Suggest: "Run `/zy-extract` to build the knowledge graph"
