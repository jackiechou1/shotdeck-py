from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin

from playwright.sync_api import Error, Locator, Page

from .constants import (
    DEFAULT_SELECTORS,
    FIELD_KEYS,
    INVALID_FS_CHARS,
    MULTISPACE_RE,
    SHOT_ID_RE,
    TITLE_ID_RE,
    YEAR_RE,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def local_now() -> datetime:
    return datetime.now().astimezone()


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def normalize_space(value: str) -> str:
    return MULTISPACE_RE.sub(" ", value or "").strip()


def sanitize_component(value: str, fallback: str) -> str:
    cleaned = INVALID_FS_CHARS.sub("_", normalize_space(value))
    return cleaned or fallback


def build_folder_name(movie_name: str, release_year: int | str | None, title_id: str | None) -> str:
    year_value = release_year if release_year not in (None, "") else "UnknownYear"
    safe_name = sanitize_component(movie_name or "Unknown Title", "Unknown Title")
    safe_title_id = sanitize_component(title_id or "unknown", "unknown")
    return f"{safe_name} ({year_value}) [{safe_title_id}]"


def split_values(raw_value: str) -> list[str]:
    if not raw_value:
        return []
    normalized = raw_value.replace("•", "|").replace("·", "|")
    parts = [normalize_space(part) for part in re.split(r"\s*\|\s*|,\s*|\n+", normalized)]
    return dedupe_preserve_order([part for part in parts if part])


def dedupe_preserve_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        key = value.lower()
        if not value or key in seen:
            continue
        seen.add(key)
        ordered.append(value)
    return ordered


def parse_year(value: str | None) -> int | None:
    match = YEAR_RE.search(value or "")
    return int(match.group(0)) if match else None


def parse_shot_id(*values: str | None) -> str | None:
    for value in values:
        match = SHOT_ID_RE.search(value or "")
        if match:
            return match.group(1)
    return None


def parse_title_id(*values: str | None) -> str | None:
    for value in values:
        match = TITLE_ID_RE.search(value or "")
        if match:
            return match.group(1)
    return None


def array_to_csv(value: Any) -> str:
    if isinstance(value, list):
        return " | ".join(str(item) for item in value if str(item).strip())
    return str(value or "")


def best_non_empty(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", [], {}):
            return value
    return values[-1] if values else None


def deep_merge_dict(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge_dict(merged[key], value)
        else:
            merged[key] = value
    return merged


def parse_active_filters(entries: list[str]) -> dict[str, list[str]]:
    parsed: dict[str, list[str]] = {}
    for entry in entries:
        if "=" not in entry:
            continue
        key, raw_values = entry.split("=", 1)
        parsed[normalize_space(key)] = [normalize_space(part) for part in raw_values.split(",") if normalize_space(part)]
    return parsed


def first_matching_locator(root: Page | Locator, selectors: list[str]) -> Locator | None:
    for selector in selectors:
        locator = root.locator(selector)
        try:
            if locator.count() > 0:
                return locator.first
        except Error:
            continue
    return None


def read_text(locator: Locator | None) -> str | None:
    if locator is None:
        return None
    try:
        return normalize_space(locator.inner_text(timeout=1000))
    except Error:
        return None


def absolute_url(base_url: str, value: str | None) -> str | None:
    return urljoin(base_url, value) if value else None


def serialize_capture_context(run_id: str, args: argparse.Namespace) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "browse_url": args.browse_url,
        "search_term": args.search_term,
        "sort_by": args.sort_by,
        "active_filters": parse_active_filters(args.active_filter),
        "seen_at": utc_now_iso(),
    }


def ensure_fields(payload: dict[str, Any]) -> dict[str, list[str]]:
    fields = dict(payload or {})
    for key in FIELD_KEYS:
        raw_value = fields.get(key, [])
        if isinstance(raw_value, list):
            fields[key] = dedupe_preserve_order(
                [normalize_space(str(item)) for item in raw_value if normalize_space(str(item))]
            )
        else:
            fields[key] = split_values(str(raw_value))
    return fields


def infer_movie_name_from_text(lines: list[str]) -> str | None:
    for line in lines:
        if parse_year(line):
            candidate = normalize_space(re.sub(r"\(\d{4}\)", "", line))
            if candidate:
                return candidate
    return None


def slug_for_unknown(detail_url: str | None, raw_text: str | None) -> str:
    digest = hashlib.sha1((detail_url or raw_text or str(time.time())).encode("utf-8")).hexdigest()[:10]
    return f"shot_unknown_{digest}"


def sequence_from_path(path: Path) -> int:
    match = re.match(r"(\d{6})__", path.stem)
    return int(match.group(1)) if match else 0


def guess_extension(image_url: str | None, content_type: str | None) -> str:
    lowered_url = (image_url or "").lower()
    lowered_type = (content_type or "").lower()
    if lowered_url.endswith(".png") or "image/png" in lowered_type:
        return ".png"
    if lowered_url.endswith(".webp") or "webp" in lowered_type:
        return ".webp"
    return ".jpg"


def escape_html(value: str) -> str:
    return str(value or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def load_selectors(path: Path | None) -> dict[str, list[str]]:
    if path is None:
        return DEFAULT_SELECTORS
    payload = load_json(path, {})
    if not payload:
        return DEFAULT_SELECTORS
    if "selectors" in payload and isinstance(payload["selectors"], dict):
        payload = payload["selectors"]
    return deep_merge_dict(DEFAULT_SELECTORS, payload)
