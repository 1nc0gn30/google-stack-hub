# Google Stack Hub

Daily & weekly command center, zero-dependency Python CLI, local web workstation, and JSON-RPC 2.0 stdio MCP server for utilizing every Google AI tool and contributing back to official Google AI open-source projects.

## What It Does
- **Live CLI, Auth & MCP Doctor (`google-stack doctor`)**: Audits `agy`, `gcloud`, `colab`, `gws`, `firebase`, `gemini`, `adk`, `genkit`, `google-chrome`, and configured MCP servers (`colab-mcp`, `gcloud-mcp`, `google-stack-hub`) with concrete fix commands and zero secret exposure.
- **SQLite Daily/Weekly Cadence Tracker (`google-stack log` / `google-stack brief`)**: Tracks weekly utilization score (0–100%), daily streaks, and due deliverables across all 12 Google pillars (Antigravity, Nano Banana, Workspace, Jules, Colab GPU/TPU, NotebookLM, Flow/Veo/Lyria, AI Studio, Google Cloud, Firebase, Chrome DevTools, and Google OSS PRs).
- **NotebookLM Repo Packer (`google-stack notebooklm-pack <repo>`)**: Compiles any local repository into a clean, secret-scrubbed Markdown bundle ready to drop into [NotebookLM](https://notebooklm.google.com/) for architecture reviews and Audio Overviews.
- **Google Colab GPU Notebook Forge (`google-stack colab-template <preset>`)**: Generates runnable `nbformat 4.5` `.ipynb` notebooks (`embeddinggemma2-index`, `gemma-eval`, `vr-asset-pipeline`, `audio-synth-batch`) for `colab` CLI and `colab-mcp`.
- **Google AI OSS Issue Scout (`google-stack oss-scout`)**: Queries live open issues across `google/adk-python`, `google-gemini/gemini-cli`, `google-gemini/cookbook`, `genkit-ai/genkit`, and `google/adk-js`.
- **Google Search Console CLI & MCP (`google-stack gsc`)**: Isolated OAuth login (`~/.config/google-stack-hub/gsc-gcloud`) to list verified properties, query clicks/impressions/CTR/position, identify striking-distance SEO keywords, mine 8+ word AI prompts via custom regex (`google-stack gsc longtail`), run weekly multi-property branded-search & GEO prompt delta digests (`google-stack gsc weekly-digest [--days 7] [--send-signal]`), audit sitemaps, and run URL Inspection API checks.
- **60-Second Branded Client Deep Audit PDF Generator (`google-stack audit-pdf <url>`)**: Runs live HTML/Schema/robots/sitemap crawling, headless Mobile Google Lighthouse, and optional live Search Console GEO regex extraction (`--gsc-site`), then renders a print-ready 2-page US Letter PDF + HTML + JSON report in `~/NullAITech/client-audits/`.
- **GEO Answer-Gap Report (`google-stack gsc longtail <site>`)**: Ports the Search Console "Custom (regex)" query hack to the terminal — server-side `includingRegex` filter for long, prompt-like questions, joined to the exact page that already ranks for each one, split into true answer gaps (position <= 15, no clicks) vs ranking gaps (position 16+). See [`docs/geo-answer-gap-playbook.md`](docs/geo-answer-gap-playbook.md).
- **31 Official Google AI Repo Catalog (`google-stack catalog`)**: Searchable directory of Google's official CLIs, ADK frameworks, GenAI SDKs, cookbooks, and edge runtimes.

## Quick Start

```bash
# 1. Audit local Google CLIs, auth readiness & MCP servers
google-stack doctor

# 2. Print today's prioritized execution brief + live Google OSS issues
google-stack brief

# 3. Log a completed Google tool session
google-stack log antigravity "Shipped ChromaFlow MR v7.2.0"

# 4. Pack any repository for Google NotebookLM
google-stack notebooklm-pack ./my-project

# 5. Generate a GPU notebook for Google Colab
google-stack colab-template embeddinggemma2-index

# 6. Start the local Web Workstation on http://127.0.0.1:8194
google-stack serve --port 8194
```

## MCP Server Configuration

Add to `~/.gemini/config/mcp_config.json` (or Claude Code / Codex / Hermes MCP config):

```json
{
  "mcpServers": {
    "google-stack-hub": {
      "command": "google-stack",
      "args": ["mcp"]
    }
  }
}
```

Exposed MCP tools:
1. `google_stack_doctor`
2. `google_stack_daily_brief`
3. `google_stack_log_usage`
4. `google_stack_oss_scout`
5. `google_stack_notebooklm_pack`
6. `google_stack_colab_notebook`
7. `google_stack_catalog`

## Support & Attribution
100% free and open-access. Optional support: [Buy Us a Coffee](https://buy.stripe.com/3cIfZg27PdKo2D64Ocfw40X) • SOL: `GG2eQbVh8ut1BK6j1A2tz7pSySdLpD38BgyEhGcxdXoK`.

Engineered by Neal Frazier Tech ([@1nc0gn30](https://github.com/1nc0gn30)) • [NullAI Platform](https://nullai.tech)
