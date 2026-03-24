---
description: Copy a local text file into documents for KG extraction
argument-hint: <filepath>
---

Copy the local file `$ARGUMENTS` into the documents directory.

Steps:
1. Verify the file exists
2. Run: `./kg ingest file $ARGUMENTS`
3. Report the output filename
4. Suggest: "Run `/zy-extract` to build the knowledge graph"
