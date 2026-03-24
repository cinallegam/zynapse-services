#!/usr/bin/env python3
"""
Send a video URL to Gemini CLI for detailed analysis and summary.
Uses Gemini CLI headless mode (-p) — no API key needed, just Google Account auth.

Usage:
  python3 scripts/gemini_video.py <video-url> <output-file>

Requires:
  Gemini CLI installed: npm install -g @google/gemini-cli
  Authenticated: run `gemini` once to login with Google Account
"""

import json
import os
import subprocess
import sys
import time

GEMINI_CMD = os.environ.get("GEMINI_CMD", "gemini")

PROMPT = """Watch this video carefully and provide a comprehensive, detailed summary for knowledge graph extraction.

Structure your response as:

## TITLE
The title/topic of the video

## SPEAKERS
List all speakers, their roles/titles, and organizations (if identifiable)

## KEY CONCEPTS
List every important concept, technology, methodology, framework, tool, or idea discussed.
For each, provide a 1-2 sentence explanation of what it is and how it was discussed.

## KEY RELATIONSHIPS
List relationships between concepts, such as:
- "X uses Y"
- "A depends on B"
- "C is a type of D"
- "E was created by F"
- "G solves problem H"

## DETAILED NOTES
Chronological, detailed notes capturing:
- Main arguments and claims
- Technical details and specifications
- Examples and case studies mentioned
- Data points, statistics, or metrics shared
- Recommendations and best practices
- Contrasts and comparisons made
- Opinions and predictions stated

## QUOTES
Notable exact quotes from speakers (if clearly audible)

## REFERENCES
Any tools, papers, books, websites, or resources mentioned

Be thorough — include everything that could be useful for building a knowledge graph.
Do NOT skip details. More is better.

Video URL: {url}"""


def check_gemini_cli():
    """Verify Gemini CLI is installed."""
    try:
        result = subprocess.run(
            [GEMINI_CMD, "--version"],
            capture_output=True, text=True, timeout=15
        )
        if result.returncode == 0:
            version = result.stdout.strip()
            print(f"  Gemini CLI: {version}", file=sys.stderr)
            return True
    except FileNotFoundError:
        pass

    print("Error: Gemini CLI not found", file=sys.stderr)
    print("Install: npm install -g @google/gemini-cli", file=sys.stderr)
    print("Auth:    gemini  (run once to login)", file=sys.stderr)
    return False


def call_gemini_cli(video_url: str) -> str:
    """Call Gemini CLI in headless mode to analyze video."""
    prompt = PROMPT.format(url=video_url)

    cmd = [GEMINI_CMD, "-p", prompt]

    print(f"  Running Gemini CLI headless...", file=sys.stderr)
    print(f"  This may take 1-5 minutes for video analysis...", file=sys.stderr)

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=600,
        cwd=os.environ.get("HOME", "/tmp"),
    )

    if result.returncode != 0:
        stderr = result.stderr.strip()
        if "authenticate" in stderr.lower() or "login" in stderr.lower():
            raise Exception(
                "Gemini CLI not authenticated.\n"
                "Run `gemini` once to login with your Google Account."
            )
        raise Exception(f"Gemini CLI error (exit {result.returncode}):\n{stderr[:500]}")

    output = result.stdout.strip()
    if not output:
        raise Exception("Gemini CLI returned empty output. The video may not be accessible.")

    return output


def main():
    if len(sys.argv) < 3:
        print("Usage: python3 gemini_video.py <video-url> <output-file>", file=sys.stderr)
        print("\nRequires: npm install -g @google/gemini-cli", file=sys.stderr)
        sys.exit(1)

    video_url = sys.argv[1]
    output_file = sys.argv[2]

    if not check_gemini_cli():
        sys.exit(1)

    print(f"  URL: {video_url}", file=sys.stderr)

    start = time.time()
    summary = call_gemini_cli(video_url)
    elapsed = time.time() - start

    print(f"  Gemini responded in {elapsed:.1f}s", file=sys.stderr)

    header = (
        f"SOURCE: {video_url}\n"
        f"TYPE: video (summarized by Gemini CLI)\n"
        f"PROCESSED: {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"{'=' * 60}\n\n"
    )

    with open(output_file, "w", encoding="utf-8") as f:
        f.write(header + summary)

    chars = len(summary)
    print(f"  Output: {chars:,} chars → {output_file}", file=sys.stderr)


if __name__ == "__main__":
    main()
