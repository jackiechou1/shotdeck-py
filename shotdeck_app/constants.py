from __future__ import annotations

import re

FIELD_KEYS = [
    "tags",
    "genre",
    "director",
    "editor",
    "colors",
    "actors",
    "shot_time",
    "time_period",
    "frame_size",
    "shot_type",
    "composition",
    "lens_size",
    "lighting",
    "lighting_type",
    "interior_exterior",
    "number_of_people",
    "gender",
    "age",
    "ethnicity",
]

TITLE_INDEX_COLUMNS = [
    "sequence_in_title",
    "shot_id",
    "movie_name",
    "release_year",
    "image_file",
    "detail_url",
    "tags",
    "genre",
    "director",
    "editor",
    "colors",
    "actors",
    "shot_time",
    "time_period",
    "frame_size",
    "shot_type",
    "composition",
    "lens_size",
    "lighting",
    "lighting_type",
    "interior_exterior",
    "number_of_people",
    "gender",
    "age",
    "ethnicity",
    "file_sha256",
    "image_width",
    "image_height",
    "downloaded_at",
    "last_run_id",
]

MANIFEST_COLUMNS = [
    "title_id",
    "movie_name",
    "release_year",
    "folder_name",
    "sequence_in_title",
    "shot_id",
    "relative_image_path",
    "relative_metadata_path",
    "detail_url",
    "tags",
    "genre",
    "director",
    "editor",
    "colors",
    "actors",
    "shot_time",
    "time_period",
    "frame_size",
    "shot_type",
    "composition",
    "lens_size",
    "lighting",
    "lighting_type",
    "interior_exterior",
    "number_of_people",
    "gender",
    "age",
    "ethnicity",
    "file_sha256",
    "image_width",
    "image_height",
    "downloaded_at",
    "first_seen_run_id",
    "last_seen_run_id",
]

LABEL_ALIASES = {
    "tags": ["tags", "tag"],
    "genre": ["genre", "genres"],
    "director": ["director", "directors"],
    "editor": ["editor", "editors"],
    "colors": ["colors", "color", "colour", "color palette", "colour palette"],
    "actors": ["actors", "actor", "cast"],
    "shot_time": ["shot time", "time of day"],
    "time_period": ["time period", "period"],
    "frame_size": ["frame size", "framing"],
    "shot_type": ["shot type", "camera angle"],
    "composition": ["composition"],
    "lens_size": ["lens size", "lens"],
    "lighting": ["lighting"],
    "lighting_type": ["lighting type"],
    "interior_exterior": ["interior/exterior", "interior exterior", "location"],
    "number_of_people": ["number of people", "people"],
    "gender": ["gender"],
    "age": ["age"],
    "ethnicity": ["ethnicity"],
}

FIELD_LABEL_LOOKUP = {
    re.sub(r"[^a-z0-9]+", " ", alias.lower()).strip(): canonical
    for canonical, aliases in LABEL_ALIASES.items()
    for alias in aliases
}

DEFAULT_SELECTORS = {
    "browse_ready": ["body"],
    "shot_cards": [
        "a.gallerythumb[data-shotid]",
        "div.outerimage[data-shotid]",
        "[data-shot-id]",
        "a[href*='/shot/']",
        "a[href*='/shots/']",
        ".shot-card",
        ".shot",
        ".grid-item",
    ],
    "card_click_target": [],
    "modal_root": ["[role='dialog']", ".ReactModal__Content", ".modal-content", ".modal"],
    "modal_close": [
        "button[aria-label='Close']",
        "button[title='Close']",
        ".modal-close",
        "[data-dismiss='modal']",
    ],
    "field_rows": [
        "dl > div",
        "dl",
        "[class*='metadata'] [class*='row']",
        "[class*='meta'] [class*='row']",
        "li",
    ],
    "field_label": ["dt", "[class*='label']", "strong", "h6", "h5"],
    "field_value": ["dd", "[class*='value']", "a", "span", "p"],
    "title_name": ["h1", "h2", "[class*='title']"],
    "title_year": ["time", "[class*='year']"],
}

INVALID_FS_CHARS = re.compile(r'[\\/:*?"<>|]')
MULTISPACE_RE = re.compile(r"\s+")
SHOT_ID_RE = re.compile(r"(shot_[A-Za-z0-9_-]+)", re.IGNORECASE)
TITLE_ID_RE = re.compile(r"(title_[A-Za-z0-9_-]+)", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
