# Repository Guidelines

## Project Structure & Module Organization
This repository is a small Python CLI for crawling ShotDeck and writing a local archive. Use `shotdeck_mvp.py` as the top-level entry point. Core logic lives in `shotdeck_app/`: `cli.py` defines arguments, `crawler.py` drives Playwright, `archive.py` writes files and indexes, `constants.py` holds schema/selectors, and `utils.py` contains shared helpers. Design notes live in `docs/`. `shotdeck_archive_test/` is a sample output fixture, not source code. Treat `.shotdeck_profile*` and other browser-profile folders as local runtime state.

## Build, Test, and Development Commands
Use Python 3.10+.

```bash
python -m pip install playwright pillow
python -m playwright install chromium
python shotdeck_mvp.py --browse-url "https://shotdeck.com/browse/stills" --manual-login --user-data-dir ".shotdeck_profile" --limit 50
python shotdeck_mvp.py --browse-url "https://shotdeck.com/browse/stills" --selectors-config ".\\shotdeck_selectors.example.json"
```

The first two commands install runtime dependencies. The third runs the crawler with a persistent browser profile for manual login. The fourth is the preferred debug path when ShotDeck DOM selectors change.

## Coding Style & Naming Conventions
Follow the existing style: 4-space indentation, type hints on public functions, `from __future__ import annotations`, and small single-purpose helpers. Use `snake_case` for functions, variables, and module names; use `PascalCase` for classes such as `ArchiveManager` and `ShotdeckCrawler`. Keep filesystem and JSON field names aligned with current output keys like `title.json`, `index.csv`, and `capture_history`. No formatter or linter is configured here, so keep changes PEP 8 compliant and consistent with surrounding code.

## Testing Guidelines
There is no automated test suite in this checkout yet. Validate changes by running a small crawl with `--limit 1` or `--limit 5` against a disposable archive root, then inspect `_manifest/manifest.csv`, movie-level `index.csv`, and generated metadata JSON. When changing selectors or archive layout, compare results against `shotdeck_archive_test/` to catch schema regressions.

## Commit & Pull Request Guidelines
Git history is not available in this directory, so no repository-specific commit convention can be inferred. Use short imperative commit subjects such as `Add fallback for modal selector parsing`. PRs should explain the crawl scenario tested, list any selector or schema changes, and include sample output paths or screenshots when HTML/contact sheet generation changes.
