from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover
    Image = None
    ImageOps = None

from .constants import FIELD_KEYS, MANIFEST_COLUMNS, TITLE_INDEX_COLUMNS
from .utils import (
    array_to_csv,
    best_non_empty,
    build_folder_name,
    dedupe_preserve_order,
    ensure_fields,
    escape_html,
    load_json,
    sequence_from_path,
    slug_for_unknown,
    utc_now_iso,
    write_json,
)


@dataclass
class ExistingRecord:
    metadata_path: Path
    data: dict[str, Any]

    @property
    def folder_name(self) -> str:
        return self.metadata_path.parent.parent.name


class ArchiveManager:
    def __init__(self, archive_root: Path, generate_contact_sheet: bool = True, generate_index_html: bool = True) -> None:
        self.archive_root = archive_root
        self.generate_contact_sheet_enabled = generate_contact_sheet
        self.generate_index_html_enabled = generate_index_html
        self.manifest_dir = archive_root / "_manifest"
        self.runs_dir = self.manifest_dir / "runs"
        self.errors_path = self.manifest_dir / "errors.jsonl"
        self.shot_index: dict[str, ExistingRecord] = {}
        self.detail_index: dict[str, ExistingRecord] = {}
        self.sha_index: dict[str, ExistingRecord] = {}
        self.next_sequence_by_folder: dict[str, int] = {}
        self.title_shot_counts: dict[str, int] = {}
        self.folder_name_by_title_key: dict[str, str] = {}
        self.ensure_base_layout()
        self.load_existing_records()

    def ensure_base_layout(self) -> None:
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        if not self.errors_path.exists():
            self.errors_path.write_text("", encoding="utf-8")
        manifest_path = self.manifest_dir / "manifest.csv"
        if not manifest_path.exists():
            self.write_csv(manifest_path, MANIFEST_COLUMNS, [])

    def build_run_id(self, prefix: str) -> str:
        existing = sorted(self.runs_dir.glob(f"{prefix}_*.json"))
        return f"{prefix}_{len(existing) + 1:03d}"

    def load_existing_records(self) -> None:
        self.shot_index.clear()
        self.detail_index.clear()
        self.sha_index.clear()
        self.next_sequence_by_folder.clear()
        self.title_shot_counts.clear()
        self.folder_name_by_title_key.clear()
        for metadata_path in self.archive_root.rglob("metadata/*.json"):
            data = load_json(metadata_path, {})
            if not isinstance(data, dict):
                continue
            record = ExistingRecord(metadata_path=metadata_path, data=data)
            if data.get("shot_id"):
                self.shot_index[data["shot_id"]] = record
            if data.get("detail_url"):
                self.detail_index[data["detail_url"]] = record
            if data.get("file_sha256"):
                self.sha_index[data["file_sha256"]] = record
            folder_name = metadata_path.parent.parent.name
            self.next_sequence_by_folder[folder_name] = max(
                self.next_sequence_by_folder.get(folder_name, 0),
                sequence_from_path(metadata_path),
            )
            title_key = self.build_title_key(data.get("title_id"), folder_name)
            self.title_shot_counts[title_key] = self.title_shot_counts.get(title_key, 0) + 1
            self.folder_name_by_title_key[title_key] = folder_name

    def log_error(self, payload: dict[str, Any]) -> None:
        self.errors_path.parent.mkdir(parents=True, exist_ok=True)
        with self.errors_path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False))
            handle.write("\n")

    def write_csv(self, path: Path, headers: list[str], rows: list[dict[str, Any]]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    def find_existing(self, shot_id: str | None, detail_url: str | None, sha256_value: str | None = None) -> ExistingRecord | None:
        if shot_id and shot_id in self.shot_index:
            return self.shot_index[shot_id]
        if detail_url and detail_url in self.detail_index:
            return self.detail_index[detail_url]
        if sha256_value and sha256_value in self.sha_index:
            return self.sha_index[sha256_value]
        return None

    def next_sequence(self, folder_name: str) -> int:
        value = self.next_sequence_by_folder.get(folder_name, 0) + 1
        self.next_sequence_by_folder[folder_name] = value
        return value

    def build_title_key(self, title_id: str | None, folder_name: str) -> str:
        return title_id if title_id and title_id != "unknown" else folder_name

    def resolve_folder_name(self, title_id: str | None, movie_name: str | None, release_year: int | str | None) -> str:
        fallback_folder = build_folder_name(movie_name or "Unknown Title", release_year, title_id)
        title_key = self.build_title_key(title_id, fallback_folder)
        return self.folder_name_by_title_key.get(title_key, fallback_folder)

    def get_title_shot_count(self, title_id: str | None, movie_name: str | None, release_year: int | str | None) -> int:
        folder_name = self.resolve_folder_name(title_id, movie_name, release_year)
        title_key = self.build_title_key(title_id, folder_name)
        return self.title_shot_counts.get(title_key, 0)

    def list_known_titles(self) -> list[dict[str, Any]]:
        titles: list[dict[str, Any]] = []
        movie_dirs = sorted(path for path in self.archive_root.iterdir() if path.is_dir() and path.name != "_manifest")
        for movie_dir in movie_dirs:
            title_path = movie_dir / "title.json"
            title_payload = load_json(title_path, {}) if title_path.exists() else {}
            first_metadata = {}
            metadata_dir = movie_dir / "metadata"
            if metadata_dir.exists():
                first_metadata_path = next(iter(sorted(metadata_dir.glob("*.json"))), None)
                if first_metadata_path is not None:
                    first_metadata = load_json(first_metadata_path, {}) or {}
            title_id = best_non_empty(title_payload.get("title_id"), first_metadata.get("title_id"), "unknown")
            movie_name = best_non_empty(title_payload.get("movie_name"), first_metadata.get("movie_name"), movie_dir.name)
            release_year = best_non_empty(title_payload.get("release_year"), first_metadata.get("release_year"))
            source_title_url = best_non_empty(title_payload.get("source_title_url"), first_metadata.get("source_title_url"))
            title_key = self.build_title_key(title_id, movie_dir.name)
            titles.append(
                {
                    "title_key": title_key,
                    "title_id": title_id,
                    "movie_name": movie_name,
                    "release_year": release_year,
                    "source_title_url": source_title_url,
                    "folder_name": movie_dir.name,
                    "shot_count": self.title_shot_counts.get(title_key, 0),
                }
            )
        return titles

    def remember_title_source(
        self,
        title_id: str | None,
        movie_name: str | None,
        release_year: int | str | None,
        source_title_url: str | None,
    ) -> None:
        if not source_title_url:
            return
        folder_name = self.resolve_folder_name(title_id, movie_name, release_year)
        title_key = self.build_title_key(title_id, folder_name)
        self.folder_name_by_title_key[title_key] = folder_name
        title_path = self.archive_root / folder_name / "title.json"
        existing = load_json(title_path, {}) or {}
        title_payload = {
            "title_id": best_non_empty(existing.get("title_id"), title_id, "unknown"),
            "movie_name": best_non_empty(existing.get("movie_name"), movie_name, folder_name),
            "release_year": best_non_empty(existing.get("release_year"), release_year),
            "media_type": existing.get("media_type", "Unknown"),
            "folder_name": folder_name,
            "source_title_url": best_non_empty(existing.get("source_title_url"), source_title_url),
            "first_seen_run_id": existing.get("first_seen_run_id"),
            "last_seen_run_id": existing.get("last_seen_run_id"),
            "shot_count": existing.get("shot_count", self.title_shot_counts.get(title_key, 0)),
            "created_at": existing.get("created_at", utc_now_iso()),
            "updated_at": utc_now_iso(),
        }
        write_json(title_path, title_payload)

    def index_record(self, record: ExistingRecord) -> None:
        if record.data.get("shot_id"):
            self.shot_index[record.data["shot_id"]] = record
        if record.data.get("detail_url"):
            self.detail_index[record.data["detail_url"]] = record
        if record.data.get("file_sha256"):
            self.sha_index[record.data["file_sha256"]] = record
        folder_name = record.folder_name
        title_key = self.build_title_key(record.data.get("title_id"), folder_name)
        self.folder_name_by_title_key[title_key] = folder_name

    def measure_image(self, image_path: Path) -> tuple[int | None, int | None]:
        if Image is None:
            return None, None
        try:
            with Image.open(image_path) as image:
                return image.width, image.height
        except Exception:
            return None, None

    def merge_metadata(self, existing: dict[str, Any], partial: dict[str, Any], capture_context: dict[str, Any]) -> dict[str, Any]:
        merged = dict(existing)
        merged["title_id"] = best_non_empty(existing.get("title_id"), partial.get("title_id"), "unknown")
        merged["movie_name"] = best_non_empty(existing.get("movie_name"), partial.get("movie_name"), "Unknown Title")
        merged["release_year"] = best_non_empty(existing.get("release_year"), partial.get("release_year"))
        merged["source_title_url"] = best_non_empty(existing.get("source_title_url"), partial.get("source_title_url"))
        merged["detail_url"] = best_non_empty(existing.get("detail_url"), partial.get("detail_url"))
        merged["image_url"] = best_non_empty(existing.get("image_url"), partial.get("image_url"))
        old_raw = existing.get("raw", {}).get("modal_text")
        new_raw = partial.get("raw", {}).get("modal_text")
        merged["raw"] = {
            "modal_text": old_raw if len(old_raw or "") >= len(new_raw or "") else new_raw,
            "modal_html_path": best_non_empty(
                existing.get("raw", {}).get("modal_html_path"),
                partial.get("raw", {}).get("modal_html_path"),
            ),
        }
        merged_fields = ensure_fields(existing.get("fields", {}))
        new_fields = ensure_fields(partial.get("fields", {}))
        for key in FIELD_KEYS:
            merged_fields[key] = dedupe_preserve_order([*merged_fields.get(key, []), *new_fields.get(key, [])])
        merged["fields"] = merged_fields
        capture_history = list(existing.get("capture_history", []))
        context_key = json.dumps(capture_context, ensure_ascii=False, sort_keys=True)
        existing_keys = {json.dumps(item, ensure_ascii=False, sort_keys=True) for item in capture_history if isinstance(item, dict)}
        if context_key not in existing_keys:
            capture_history.append(capture_context)
        merged["capture_history"] = capture_history
        return merged

    def persist_shot(
        self,
        partial: dict[str, Any],
        image_bytes: bytes | None,
        image_ext: str,
        capture_context: dict[str, Any],
    ) -> tuple[str, dict[str, Any], bool]:
        existing = self.find_existing(partial.get("shot_id"), partial.get("detail_url"))
        if existing:
            merged = self.merge_metadata(existing.data, partial, capture_context)
            if merged != existing.data:
                write_json(existing.metadata_path, merged)
                existing.data = merged
            return existing.folder_name, merged, True

        folder_name = build_folder_name(partial.get("movie_name"), partial.get("release_year"), partial.get("title_id"))
        movie_dir = self.archive_root / folder_name
        images_dir = movie_dir / "images"
        metadata_dir = movie_dir / "metadata"
        images_dir.mkdir(parents=True, exist_ok=True)
        metadata_dir.mkdir(parents=True, exist_ok=True)
        title_key = self.build_title_key(partial.get("title_id"), folder_name)
        self.folder_name_by_title_key[title_key] = folder_name

        shot_id = partial.get("shot_id") or slug_for_unknown(partial.get("detail_url"), partial.get("raw", {}).get("modal_text"))
        sequence = self.next_sequence(folder_name)
        image_name = f"{sequence:06d}__{shot_id}{image_ext}" if image_bytes else ""
        metadata_name = f"{sequence:06d}__{shot_id}.json"
        image_path = images_dir / image_name
        metadata_path = metadata_dir / metadata_name

        sha256_value = None
        image_width = None
        image_height = None
        downloaded_at = None
        if image_bytes:
            sha256_value = hashlib.sha256(image_bytes).hexdigest()
            fallback_existing = self.find_existing(partial.get("shot_id"), partial.get("detail_url"), sha256_value)
            if fallback_existing:
                merged = self.merge_metadata(fallback_existing.data, partial, capture_context)
                if merged != fallback_existing.data:
                    write_json(fallback_existing.metadata_path, merged)
                    fallback_existing.data = merged
                return fallback_existing.folder_name, merged, True
            image_path.write_bytes(image_bytes)
            downloaded_at = utc_now_iso()
            image_width, image_height = self.measure_image(image_path)

        record = {
            "shot_id": shot_id,
            "title_id": partial.get("title_id") or "unknown",
            "movie_name": partial.get("movie_name") or "Unknown Title",
            "release_year": partial.get("release_year"),
            "source_title_url": partial.get("source_title_url"),
            "sequence_in_title": sequence,
            "detail_url": partial.get("detail_url"),
            "image_url": partial.get("image_url"),
            "local_image_path": f"images/{image_name}" if image_name else None,
            "file_sha256": sha256_value,
            "image_width": image_width,
            "image_height": image_height,
            "downloaded_at": downloaded_at,
            "fields": ensure_fields(partial.get("fields", {})),
            "capture_history": [capture_context],
            "raw": {
                "modal_text": partial.get("raw", {}).get("modal_text"),
                "modal_html_path": partial.get("raw", {}).get("modal_html_path"),
            },
        }
        write_json(metadata_path, record)
        stored = ExistingRecord(metadata_path=metadata_path, data=record)
        self.title_shot_counts[title_key] = self.title_shot_counts.get(title_key, 0) + 1
        self.index_record(stored)
        return folder_name, record, False

    def rebuild_indexes(self) -> None:
        manifest_rows: list[dict[str, Any]] = []
        movie_dirs = sorted(path for path in self.archive_root.iterdir() if path.is_dir() and path.name != "_manifest")
        for movie_dir in movie_dirs:
            metadata_dir = movie_dir / "metadata"
            if not metadata_dir.exists():
                continue
            title_rows: list[dict[str, Any]] = []
            shot_payloads: list[dict[str, Any]] = []
            for metadata_path in sorted(metadata_dir.glob("*.json")):
                data = load_json(metadata_path, {})
                if not data:
                    continue
                shot_payloads.append(data)
                title_rows.append(self.build_title_index_row(data))
                manifest_rows.append(self.build_manifest_row(movie_dir.name, metadata_path.relative_to(self.archive_root), data))
            self.write_csv(movie_dir / "index.csv", TITLE_INDEX_COLUMNS, title_rows)
            self.write_title_json(movie_dir, shot_payloads)
            if self.generate_index_html_enabled:
                self.write_title_html(movie_dir, shot_payloads)
            if self.generate_contact_sheet_enabled:
                self.write_contact_sheet(movie_dir, shot_payloads)
        self.write_csv(self.manifest_dir / "manifest.csv", MANIFEST_COLUMNS, manifest_rows)

    def build_title_index_row(self, data: dict[str, Any]) -> dict[str, Any]:
        row = {
            "sequence_in_title": data.get("sequence_in_title"),
            "shot_id": data.get("shot_id"),
            "movie_name": data.get("movie_name"),
            "release_year": data.get("release_year"),
            "image_file": Path(data.get("local_image_path") or "").name,
            "detail_url": data.get("detail_url"),
            "file_sha256": data.get("file_sha256"),
            "image_width": data.get("image_width"),
            "image_height": data.get("image_height"),
            "downloaded_at": data.get("downloaded_at"),
            "last_run_id": (data.get("capture_history") or [{}])[-1].get("run_id"),
        }
        for key in FIELD_KEYS:
            row[key] = array_to_csv(data.get("fields", {}).get(key, []))
        return row

    def build_manifest_row(self, folder_name: str, metadata_relative_path: Path, data: dict[str, Any]) -> dict[str, Any]:
        first_capture = (data.get("capture_history") or [{}])[0]
        last_capture = (data.get("capture_history") or [{}])[-1]
        row = {
            "title_id": data.get("title_id"),
            "movie_name": data.get("movie_name"),
            "release_year": data.get("release_year"),
            "folder_name": folder_name,
            "sequence_in_title": data.get("sequence_in_title"),
            "shot_id": data.get("shot_id"),
            "relative_image_path": f"{folder_name}/{data.get('local_image_path')}" if data.get("local_image_path") else "",
            "relative_metadata_path": str(metadata_relative_path).replace("\\", "/"),
            "detail_url": data.get("detail_url"),
            "file_sha256": data.get("file_sha256"),
            "image_width": data.get("image_width"),
            "image_height": data.get("image_height"),
            "downloaded_at": data.get("downloaded_at"),
            "first_seen_run_id": first_capture.get("run_id"),
            "last_seen_run_id": last_capture.get("run_id"),
        }
        for key in FIELD_KEYS:
            row[key] = array_to_csv(data.get("fields", {}).get(key, []))
        return row

    def write_title_json(self, movie_dir: Path, shot_payloads: list[dict[str, Any]]) -> None:
        title_path = movie_dir / "title.json"
        existing = load_json(title_path, {}) or {}
        if shot_payloads:
            first = shot_payloads[0]
            title_payload = {
                "title_id": best_non_empty(existing.get("title_id"), first.get("title_id"), "unknown"),
                "movie_name": best_non_empty(existing.get("movie_name"), first.get("movie_name"), movie_dir.name),
                "release_year": best_non_empty(existing.get("release_year"), first.get("release_year")),
                "media_type": existing.get("media_type", "Unknown"),
                "folder_name": movie_dir.name,
                "source_title_url": best_non_empty(existing.get("source_title_url"), first.get("source_title_url")),
                "first_seen_run_id": best_non_empty(existing.get("first_seen_run_id"), (shot_payloads[0].get("capture_history") or [{}])[0].get("run_id")),
                "last_seen_run_id": best_non_empty((shot_payloads[-1].get("capture_history") or [{}])[-1].get("run_id"), existing.get("last_seen_run_id")),
                "shot_count": len(shot_payloads),
                "created_at": existing.get("created_at", utc_now_iso()),
                "updated_at": utc_now_iso(),
            }
        else:
            title_payload = {
                "title_id": existing.get("title_id", "unknown"),
                "movie_name": existing.get("movie_name", movie_dir.name),
                "release_year": existing.get("release_year"),
                "media_type": existing.get("media_type", "Unknown"),
                "folder_name": movie_dir.name,
                "source_title_url": existing.get("source_title_url"),
                "first_seen_run_id": existing.get("first_seen_run_id"),
                "last_seen_run_id": existing.get("last_seen_run_id"),
                "shot_count": 0,
                "created_at": existing.get("created_at", utc_now_iso()),
                "updated_at": utc_now_iso(),
            }
        write_json(title_path, title_payload)

    def write_title_html(self, movie_dir: Path, shot_payloads: list[dict[str, Any]]) -> None:
        title_info = load_json(movie_dir / "title.json", {}) or {}
        cards = []
        for payload in sorted(shot_payloads, key=lambda item: item.get("sequence_in_title") or 0):
            image_path = payload.get("local_image_path") or ""
            detail_url = payload.get("detail_url") or ""
            tags = array_to_csv(payload.get("fields", {}).get("tags", []))
            actors = array_to_csv(payload.get("fields", {}).get("actors", []))
            colors = array_to_csv(payload.get("fields", {}).get("colors", []))
            shot_type = array_to_csv(payload.get("fields", {}).get("shot_type", []))
            cards.append(
                f"<article class='card'><a href='{escape_html(image_path)}' target='_blank' rel='noreferrer'>"
                f"<img src='{escape_html(image_path)}' alt='{escape_html(payload.get('shot_id') or '')}'></a>"
                f"<div class='meta'><div class='filename'>{escape_html(Path(image_path).name)}</div>"
                f"<div><strong>Tags:</strong> {escape_html(tags)}</div>"
                f"<div><strong>Actors:</strong> {escape_html(actors)}</div>"
                f"<div><strong>Colors:</strong> {escape_html(colors)}</div>"
                f"<div><strong>Shot Type:</strong> {escape_html(shot_type)}</div>"
                f"<div><a href='{escape_html(detail_url)}' target='_blank' rel='noreferrer'>{escape_html(detail_url)}</a></div>"
                f"</div></article>"
            )
        html = (
            "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            f"<title>{escape_html(title_info.get('movie_name', movie_dir.name))}</title>"
            "<style>:root{--bg:#f4efe6;--ink:#16130f;--accent:#8f4e2d;--card:#fffaf3;--line:#d9c8b3;}"
            "*{box-sizing:border-box}body{margin:0;font-family:Georgia,\"Times New Roman\",serif;color:var(--ink);"
            "background:radial-gradient(circle at top left, rgba(143,78,45,.12), transparent 30%),"
            "linear-gradient(180deg,#fbf8f2,var(--bg));}header{padding:32px 24px 12px;border-bottom:1px solid var(--line);"
            "background:rgba(255,255,255,.62);backdrop-filter:blur(10px);position:sticky;top:0}"
            "h1{margin:0;font-size:clamp(28px,5vw,48px)}p{margin:8px 0 0}.grid{display:grid;"
            "grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:18px;padding:24px}.card{background:var(--card);"
            "border:1px solid var(--line);border-radius:18px;overflow:hidden;box-shadow:0 16px 30px rgba(22,19,15,.08)}"
            "img{display:block;width:100%;height:220px;object-fit:cover;background:#ddd}.meta{padding:14px;display:grid;"
            "gap:8px;font-size:14px;line-height:1.45}.filename{font-family:\"Courier New\",monospace;font-size:12px;"
            "color:var(--accent);word-break:break-all}a{color:var(--accent);text-decoration:none}</style></head><body>"
            f"<header><h1>{escape_html(title_info.get('movie_name', movie_dir.name))}</h1>"
            f"<p>{escape_html(str(title_info.get('release_year') or 'UnknownYear'))} · {len(shot_payloads)} shots · "
            f"{escape_html(title_info.get('title_id') or 'unknown')}</p></header>"
            f"<main class='grid'>{''.join(cards)}</main></body></html>"
        )
        (movie_dir / "index.html").write_text(html, encoding="utf-8", newline="\n")

    def write_contact_sheet(self, movie_dir: Path, shot_payloads: list[dict[str, Any]]) -> None:
        if Image is None or ImageOps is None:
            return
        image_paths = [
            movie_dir / payload.get("local_image_path")
            for payload in sorted(shot_payloads, key=lambda item: item.get("sequence_in_title") or 0)
            if payload.get("local_image_path")
        ]
        image_paths = [path for path in image_paths if path.exists()]
        if not image_paths:
            return
        thumb_width, thumb_height, columns = 320, 180, 4
        rows = (len(image_paths) + columns - 1) // columns
        canvas = Image.new("RGB", (columns * thumb_width, rows * thumb_height), "#111111")
        for index, image_path in enumerate(image_paths):
            try:
                with Image.open(image_path) as image:
                    thumb = ImageOps.fit(image.convert("RGB"), (thumb_width, thumb_height))
                    canvas.paste(thumb, ((index % columns) * thumb_width, (index // columns) * thumb_height))
            except Exception:
                continue
        canvas.save(movie_dir / "contact_sheet.jpg", quality=88)

    def write_run_record(self, run_id: str, payload: dict[str, Any]) -> None:
        write_json(self.runs_dir / f"{run_id}.json", payload)
