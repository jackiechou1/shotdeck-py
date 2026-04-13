from __future__ import annotations

import base64
import json
import re
import textwrap
from typing import Any

from playwright.sync_api import BrowserContext, Error, Locator, Page, sync_playwright

from .archive import ArchiveManager
from .constants import FIELD_KEYS, FIELD_LABEL_LOOKUP
from .utils import (
    absolute_url,
    best_non_empty,
    dedupe_preserve_order,
    first_matching_locator,
    guess_extension,
    infer_movie_name_from_text,
    normalize_space,
    parse_shot_id,
    parse_title_id,
    parse_year,
    read_text,
    serialize_capture_context,
    slug_for_unknown,
    split_values,
    utc_now_iso,
)


class ShotdeckCrawler:
    def __init__(self, args, selectors: dict[str, list[str]], archive: ArchiveManager, run_id: str) -> None:
        self.args = args
        self.selectors = selectors
        self.archive = archive
        self.run_id = run_id
        self.capture_context = serialize_capture_context(run_id, args)
        self.metrics = {"titles_touched": set(), "shots_saved": 0, "shots_skipped_as_duplicate": 0, "errors": 0}

    def crawl(self) -> dict[str, Any]:
        with sync_playwright() as playwright:
            if self.args.connect_cdp_url:
                browser = playwright.chromium.connect_over_cdp(self.args.connect_cdp_url)
                context = browser.contexts[0] if browser.contexts else browser.new_context()
                page = self.pick_attached_page(context)
                page.set_default_timeout(self.args.timeout_ms)
                if not page.url or "shotdeck.com" not in page.url:
                    page.goto(self.args.browse_url, wait_until="domcontentloaded")
                self.wait_for_ready(page)
                self.process_cards(page, context)
            else:
                browser_type = getattr(playwright, self.args.browser)
                context = browser_type.launch_persistent_context(
                    user_data_dir=str(self.args.user_data_dir),
                    headless=self.args.headless,
                    viewport={"width": 1440, "height": 1200},
                )
                try:
                    page = context.pages[0] if context.pages else context.new_page()
                    page.set_default_timeout(self.args.timeout_ms)
                    page.goto(self.args.browse_url, wait_until="domcontentloaded")
                    self.handle_manual_login(page)
                    self.wait_for_ready(page)
                    self.process_cards(page, context)
                finally:
                    context.close()
        return {
            "titles_touched": len(self.metrics["titles_touched"]),
            "shots_saved": self.metrics["shots_saved"],
            "shots_skipped_as_duplicate": self.metrics["shots_skipped_as_duplicate"],
            "errors": self.metrics["errors"],
        }

    def pick_attached_page(self, context: BrowserContext) -> Page:
        for page in reversed(context.pages):
            if "shotdeck.com" in (page.url or ""):
                return page
        return context.pages[0] if context.pages else context.new_page()

    def handle_manual_login(self, page: Page) -> None:
        if not self.args.manual_login:
            return
        print(
            textwrap.dedent(
                f"""
                Manual login is enabled.
                1. Finish login in the opened browser window.
                2. Return to this terminal.
                3. Press Enter to start crawling: {self.args.browse_url}
                """
            ).strip()
        )
        input()
        page.goto(self.args.browse_url, wait_until="domcontentloaded")

    def wait_for_ready(self, page: Page) -> None:
        ready_locator = first_matching_locator(page, self.selectors.get("browse_ready", ["body"]))
        if ready_locator is None:
            return
        try:
            ready_locator.wait_for(state="visible", timeout=self.args.timeout_ms)
        except Error:
            return

    def process_cards(self, page: Page, context: BrowserContext) -> None:
        processed_keys: set[str] = set()
        current_index = 0
        stagnant_rounds = 0
        last_count = 0
        while len(processed_keys) < self.args.limit and stagnant_rounds < self.args.max_scroll_rounds:
            cards = self.find_cards(page)
            card_count = cards.count()
            if card_count == last_count:
                stagnant_rounds += 1
            else:
                stagnant_rounds = 0
                last_count = card_count
            while current_index < card_count and len(processed_keys) < self.args.limit:
                card = cards.nth(current_index)
                current_index += 1
                preview: dict[str, Any] = {}
                try:
                    preview = self.extract_card_preview(card, page.url)
                    preview_key = preview.get("shot_id") or preview.get("detail_url") or f"card-{current_index}"
                    if preview_key in processed_keys:
                        continue
                    processed_keys.add(preview_key)
                    shot_data = self.collect_shot(card, page, context, preview)
                    folder_name, _, is_duplicate = self.persist_shot(shot_data, context)
                    self.metrics["titles_touched"].add(folder_name)
                    if is_duplicate:
                        self.metrics["shots_skipped_as_duplicate"] += 1
                    else:
                        self.metrics["shots_saved"] += 1
                except Exception as exc:
                    self.metrics["errors"] += 1
                    self.archive.log_error(
                        {
                            "run_id": self.run_id,
                            "shot_id": preview.get("shot_id"),
                            "stage": "process_card",
                            "error": str(exc),
                            "time": utc_now_iso(),
                        }
                    )
                    if self.args.stop_on_error:
                        raise
            page.mouse.wheel(0, self.args.scroll_px)
            page.wait_for_timeout(self.args.scroll_delay_ms)

    def find_cards(self, page: Page) -> Locator:
        for selector in self.selectors.get("shot_cards", []):
            locator = page.locator(selector)
            try:
                if locator.count() > 0:
                    return locator
            except Error:
                continue
        raise RuntimeError("No shot cards matched the configured selectors. Update selectors and retry.")

    def extract_card_preview(self, card: Locator, base_url: str) -> dict[str, Any]:
        outer_card = card
        try:
            if "outerimage" not in (card.get_attribute("class") or ""):
                parent_outer = card.locator("xpath=ancestor-or-self::div[contains(@class,'outerimage')]")
                if parent_outer.count() > 0:
                    outer_card = parent_outer.first
        except Exception:
            outer_card = card
        snapshot = card.evaluate(
            """(node) => {
              const attrs = Object.fromEntries(node.getAttributeNames().map((name) => [name, node.getAttribute(name)]));
              const anchors = Array.from(node.querySelectorAll('a[href]')).map((el) => el.href);
              const imgs = Array.from(node.querySelectorAll('img')).map((img) => ({
                src: img.currentSrc || img.src || '',
                alt: img.alt || '',
                width: img.naturalWidth || img.width || 0,
                height: img.naturalHeight || img.height || 0
              }));
              return { text: node.innerText || '', attrs, anchors, imgs };
            }"""
        )
        detail_url = next((href for href in snapshot.get("anchors", []) if "/shot/" in href or "/shots/" in href), None)
        detail_url = absolute_url(base_url, detail_url)
        best_image = self.pick_best_image(snapshot.get("imgs", []))
        lines = [normalize_space(line) for line in snapshot.get("text", "").splitlines() if normalize_space(line)]
        joined = " ".join(lines)
        outer_attrs = outer_card.evaluate(
            """(node) => Object.fromEntries(node.getAttributeNames().map((name) => [name, node.getAttribute(name)]))"""
        )
        movie_href = None
        try:
            movie_link = outer_card.locator(".topdetails .gallerytitle a").first
            movie_href = movie_link.get_attribute("href")
        except Exception:
            movie_href = None
        movie_title = None
        try:
            movie_title = normalize_space(outer_card.locator(".topdetails .gallerytitle").first.inner_text())
        except Exception:
            movie_title = infer_movie_name_from_text(lines)
        shot_id = outer_attrs.get("data-shotid") or parse_shot_id(detail_url, joined, json.dumps(snapshot.get("attrs", {}), ensure_ascii=False))
        title_id = parse_title_id(detail_url, joined)
        if not title_id and movie_href:
            movie_match = re.search(r"/movie/(\d+)", movie_href)
            if movie_match:
                title_id = f"title_{movie_match.group(1)}"
        return {
            "shot_id": shot_id,
            "title_id": title_id,
            "movie_name": movie_title or infer_movie_name_from_text(lines),
            "release_year": int(outer_attrs["data-titleyear"]) if outer_attrs.get("data-titleyear", "").isdigit() else next((parse_year(line) for line in lines if parse_year(line)), None),
            "detail_url": detail_url or f"https://shotdeck.com/browse/stills#/shot/{shot_id}",
            "image_url": best_image.get("src") if best_image else None,
            "raw": {"modal_text": snapshot.get("text"), "modal_html_path": None},
            "_shotdeck_deckid": outer_attrs.get("data-deckid") or "0",
            "_shotdeck_ajax": bool(outer_attrs.get("data-shotid")),
        }

    def collect_shot(self, card: Locator, page: Page, context: BrowserContext, preview: dict[str, Any]) -> dict[str, Any]:
        if preview.get("_shotdeck_ajax"):
            try:
                return self.collect_from_shotdeck_ajax(page, preview)
            except Exception as exc:
                self.archive.log_error(
                    {
                        "run_id": self.run_id,
                        "shot_id": preview.get("shot_id"),
                        "stage": "shotdeck_ajax_detail",
                        "error": str(exc),
                        "time": utc_now_iso(),
                    }
                )
        strategy = self.args.open_strategy
        if strategy in ("auto", "detail-page") and preview.get("detail_url"):
            try:
                return self.collect_from_detail_page(context, preview["detail_url"], preview)
            except Exception as exc:
                self.archive.log_error(
                    {
                        "run_id": self.run_id,
                        "shot_id": preview.get("shot_id"),
                        "stage": "open_detail_page",
                        "error": str(exc),
                        "time": utc_now_iso(),
                    }
                )
        if strategy in ("auto", "modal"):
            return self.collect_from_modal(page, card, preview)
        return preview

    def collect_from_shotdeck_ajax(self, page: Page, preview: dict[str, Any]) -> dict[str, Any]:
        shot_id = preview.get("shot_id")
        if not shot_id:
            return preview
        deck_id = preview.get("_shotdeck_deckid") or "0"
        payload = page.evaluate(
            """async ({ shotId, deckId }) => {
                const detailsResp = await fetch(`/browse/shotdetailsajax/image/${shotId}/deck/${deckId}`, { credentials: 'include' });
                const detailsHtml = await detailsResp.text();
                const imageResp = await fetch(`/browse/recordviewajax/image/${shotId}/viewtype/full-size/show/1`, { credentials: 'include' });
                const imageBlob = await imageResp.blob();
                const imageType = imageBlob.type || imageResp.headers.get('content-type') || '';
                const imageBuffer = await imageBlob.arrayBuffer();
                const bytes = new Uint8Array(imageBuffer);
                let binary = '';
                const chunkSize = 0x8000;
                for (let i = 0; i < bytes.length; i += chunkSize) {
                  binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
                }
                const imageB64 = btoa(binary);
                const doc = new DOMParser().parseFromString(`<body>${detailsHtml}</body>`, 'text/html');
                const details = {};
                for (const group of doc.querySelectorAll('.detail-group')) {
                  const label = (group.querySelector('.detail-type')?.textContent || '').trim().replace(/:$/, '');
                  if (!label) continue;
                  const values = Array.from(group.querySelectorAll('.details a, .details span'))
                    .map((el) => (el.textContent || '').trim())
                    .filter((value) => value && value !== '...');
                  if (!values.length) {
                    const raw = (group.querySelector('.details')?.textContent || '').trim();
                    if (raw) values.push(raw);
                  }
                  details[label] = values;
                }
                const palette = Array.from(doc.querySelectorAll('.palette a'))
                  .map((el) => el.getAttribute('style') || '')
                  .map((style) => {
                    const match = style.match(/background-color\\s*:\\s*([^;]+)/i);
                    return match ? match[1].trim() : '';
                  })
                  .filter(Boolean);
                return {
                  detailsStatus: detailsResp.status,
                  imageStatus: imageResp.status,
                  detailsHtml,
                  details,
                  palette,
                  imageUrl: imageResp.url,
                  imageType,
                  imageB64,
                };
            }""",
            {"shotId": shot_id, "deckId": deck_id},
        )
        raw_details = payload.get("details", {})
        fields = self.map_shotdeck_fields(raw_details, payload.get("palette", []))
        return {
            **preview,
            "image_url": payload.get("imageUrl") or preview.get("image_url"),
            "fields": fields,
            "raw": {"modal_text": payload.get("detailsHtml"), "modal_html_path": None},
            "_image_bytes_b64": payload.get("imageB64"),
            "_image_content_type": payload.get("imageType"),
        }

    def map_shotdeck_fields(self, raw_details: dict[str, list[str]], palette: list[str]) -> dict[str, list[str]]:
        fields = {key: [] for key in FIELD_KEYS}
        label_map = {
            "Tags": "tags",
            "Genre": "genre",
            "Director": "director",
            "Editor": "editor",
            "Color": "colors",
            "Shot Time": "shot_time",
            "Time Period": "time_period",
            "Frame Size": "frame_size",
            "Shot Type": "shot_type",
            "Composition": "composition",
            "Lens": "lens_size",
            "Lighting": "lighting",
            "Lighting Type": "lighting_type",
            "Interior/Exterior": "interior_exterior",
            "Time of Day": "shot_time",
            "Actors": "actors",
        }
        for label, values in raw_details.items():
            target = label_map.get(label)
            if target:
                fields[target] = dedupe_preserve_order([*fields[target], *values])
        if palette:
            fields["colors"] = dedupe_preserve_order([*fields["colors"], *palette])
        return fields

    def collect_from_detail_page(self, context: BrowserContext, detail_url: str, preview: dict[str, Any]) -> dict[str, Any]:
        detail_page = context.new_page()
        try:
            detail_page.goto(detail_url, wait_until="domcontentloaded")
            detail_page.wait_for_timeout(1000)
            return self.extract_detail_payload(detail_page.locator("body"), detail_page.url, preview)
        finally:
            detail_page.close()

    def collect_from_modal(self, page: Page, card: Locator, preview: dict[str, Any]) -> dict[str, Any]:
        click_target = card
        if self.selectors.get("card_click_target"):
            locator = first_matching_locator(card, self.selectors["card_click_target"])
            if locator is not None:
                click_target = locator
        click_target.click()
        modal = first_matching_locator(page, self.selectors.get("modal_root", []))
        if modal is None:
            raise RuntimeError("Modal root was not found after clicking a shot card.")
        modal.wait_for(state="visible", timeout=self.args.timeout_ms)
        payload = self.extract_detail_payload(modal, page.url, preview)
        close_button = first_matching_locator(page, self.selectors.get("modal_close", []))
        if close_button is not None:
            close_button.click()
        else:
            page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        return payload

    def extract_detail_payload(self, root: Locator, base_url: str, preview: dict[str, Any]) -> dict[str, Any]:
        raw_text = root.inner_text(timeout=self.args.timeout_ms)
        lines = [normalize_space(line) for line in raw_text.splitlines() if normalize_space(line)]
        field_pairs = self.extract_field_pairs(root) or self.extract_fields_from_text(lines)
        title_text = read_text(first_matching_locator(root, self.selectors.get("title_name", [])))
        year_text = read_text(first_matching_locator(root, self.selectors.get("title_year", [])))
        detail_links = self.extract_links(root)
        detail_url = next((href for href in detail_links if "/shot/" in href or "/shots/" in href), preview.get("detail_url"))
        image_info = self.extract_images(root)
        best_image = self.pick_best_image(image_info)
        return {
            "shot_id": best_non_empty(preview.get("shot_id"), parse_shot_id(detail_url, raw_text), slug_for_unknown(detail_url, raw_text)),
            "title_id": best_non_empty(preview.get("title_id"), parse_title_id(detail_url, raw_text), "unknown"),
            "movie_name": best_non_empty(preview.get("movie_name"), title_text, infer_movie_name_from_text(lines), "Unknown Title"),
            "release_year": best_non_empty(
                preview.get("release_year"),
                parse_year(year_text),
                next((parse_year(line) for line in lines if parse_year(line)), None),
            ),
            "detail_url": absolute_url(base_url, detail_url),
            "image_url": best_non_empty(preview.get("image_url"), best_image.get("src") if best_image else None),
            "fields": field_pairs,
            "raw": {"modal_text": normalize_space(raw_text), "modal_html_path": None},
        }

    def extract_field_pairs(self, root: Locator) -> dict[str, list[str]]:
        parsed: dict[str, list[str]] = {key: [] for key in FIELD_KEYS}
        for row_selector in self.selectors.get("field_rows", []):
            rows = root.locator(row_selector)
            try:
                count = rows.count()
            except Error:
                continue
            if count == 0:
                continue
            matched = 0
            for index in range(count):
                row = rows.nth(index)
                label = read_text(first_matching_locator(row, self.selectors.get("field_label", []))) or ""
                if not label:
                    candidate_text = normalize_space(row.inner_text(timeout=500))
                    label = candidate_text.split("\n", 1)[0] if candidate_text else ""
                canonical_key = FIELD_LABEL_LOOKUP.get(re.sub(r"[^a-z0-9]+", " ", label.lower()).strip())
                if not canonical_key:
                    continue
                values: list[str] = []
                value_locator = first_matching_locator(row, self.selectors.get("field_value", []))
                if value_locator is not None:
                    values = split_values(value_locator.inner_text(timeout=500))
                if not values:
                    row_text = normalize_space(row.inner_text(timeout=500))
                    stripped = re.sub(rf"^{re.escape(label)}\s*:?", "", row_text, flags=re.IGNORECASE).strip()
                    values = split_values(stripped)
                parsed[canonical_key] = dedupe_preserve_order([*parsed[canonical_key], *values])
                matched += 1
            if matched:
                return parsed
        return {}

    def extract_fields_from_text(self, lines: list[str]) -> dict[str, list[str]]:
        parsed: dict[str, list[str]] = {key: [] for key in FIELD_KEYS}
        current_label: str | None = None
        for line in lines:
            normalized = re.sub(r"[^a-z0-9]+", " ", line.lower()).strip(": ").strip()
            canonical = FIELD_LABEL_LOOKUP.get(normalized)
            if canonical:
                current_label = canonical
                continue
            inline_match = re.match(r"([^:]+):\s*(.+)$", line)
            if inline_match:
                maybe_label = re.sub(r"[^a-z0-9]+", " ", inline_match.group(1).lower()).strip()
                maybe_canonical = FIELD_LABEL_LOOKUP.get(maybe_label)
                if maybe_canonical:
                    parsed[maybe_canonical] = dedupe_preserve_order([*parsed[maybe_canonical], *split_values(inline_match.group(2))])
                    current_label = maybe_canonical
                    continue
            if current_label:
                parsed[current_label] = dedupe_preserve_order([*parsed[current_label], *split_values(line)])
        return parsed

    def extract_links(self, root: Locator) -> list[str]:
        return root.evaluate("""(node) => Array.from(node.querySelectorAll('a[href]')).map((el) => el.href)""")

    def extract_images(self, root: Locator) -> list[dict[str, Any]]:
        return root.evaluate(
            """(node) => Array.from(node.querySelectorAll('img')).map((img) => ({
              src: img.currentSrc || img.src || '',
              alt: img.alt || '',
              width: img.naturalWidth || img.width || 0,
              height: img.naturalHeight || img.height || 0
            }))"""
        )

    def pick_best_image(self, images: list[dict[str, Any]]) -> dict[str, Any] | None:
        candidates = [image for image in images if image.get("src") and not image["src"].startswith("data:")]
        if not candidates:
            return None
        return max(candidates, key=lambda item: (item.get("width", 0) * item.get("height", 0), len(item.get("src", ""))))

    def persist_shot(self, payload: dict[str, Any], context: BrowserContext) -> tuple[str, dict[str, Any], bool]:
        image_bytes = None
        image_ext = ".jpg"
        if payload.get("_image_bytes_b64"):
            image_bytes = base64.b64decode(payload["_image_bytes_b64"])
            image_ext = guess_extension(payload.get("image_url"), payload.get("_image_content_type"))
        elif payload.get("image_url"):
            try:
                response = context.request.get(payload["image_url"], timeout=self.args.timeout_ms)
                if response.ok:
                    image_bytes = response.body()
                    image_ext = guess_extension(payload["image_url"], response.headers.get("content-type"))
            except Exception as exc:
                self.archive.log_error(
                    {
                        "run_id": self.run_id,
                        "shot_id": payload.get("shot_id"),
                        "stage": "download_image",
                        "error": str(exc),
                        "time": utc_now_iso(),
                    }
                )
        return self.archive.persist_shot(payload, image_bytes, image_ext, self.capture_context)
