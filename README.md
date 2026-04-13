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

