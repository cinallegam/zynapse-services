---
description: Use Gemini CLI to watch a video and save detailed summary for KG extraction
argument-hint: <youtube-url>
---

Use Gemini CLI to watch and summarize the video at `$ARGUMENTS`.

Steps:
1. Run: `./scripts/gemini.sh video $ARGUMENTS`
   - This calls `gemini -p` in headless mode to analyze the video
   - Gemini will watch the video and produce a detailed structured summary
   - Output is saved to `data/documents/`
2. If Gemini CLI is not installed, tell the user:
   - Install: `npm install -g @google/gemini-cli`
   - Auth: run `gemini` once to login with Google Account
3. Report the output filename and size
4. Suggest: "Run `/zy-extract` to build the knowledge graph from this video"
