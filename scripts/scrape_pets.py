#!/usr/bin/env python3
"""Collect Codex desktop-pet catalogs into one JSON file.

Only the information needed by the docs gallery is collected:
  * pet display name
  * sprite image URL (plus a lighter preview image when the site provides one)
  * pet page URL
  * broad categories / kinds / vibes / tags (sub-category paths are collapsed
 *   to their top-level category, e.g. "Category: Anime / Pokemon" -> "Category: Anime")

Sources:
  * https://petscodex.com/          (JSON catalog API, session token pagination)
  * https://codexpets.org/gallery   (catalog array embedded in a Next.js chunk)
  * https://petdex.dev/             (public /api/pets/search pagination)
  * https://codex-pets.net/         (public /api/pets pagination)
  * https://codexpets.net/gallery   (Next.js gallery pages, RSC payload)
  * https://codex-pets.org/pets/    (catalog object embedded in JS bundle)
  * https://www.codexpets.app/      (public Firebase Firestore query)
  * https://codingpets.com/         (public Convex pets:list query)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = ROOT / "docs" / "data" / "pets.json"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 desktop-pet-hub/1.0"
)
HEADERS = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}

SOURCES = [
    {
        "id": "petscodex",
        "name": "Pets Codex",
        "home": "https://petscodex.com/",
        "note": "Full Codex pet gallery with install commands.",
    },
    {
        "id": "codex-pets-net",
        "name": "Codex Pets (codex-pets.net)",
        "home": "https://codex-pets.net/",
        "note": "Community share site for animated pixel pets (safe mode).",
    },
    {
        "id": "codexpets-org",
        "name": "Codex Pets Gallery",
        "home": "https://codexpets.org/gallery",
        "note": "Curated gallery of Codex pet packages.",
    },
    {
        "id": "petdex",
        "name": "Petdex",
        "home": "https://petdex.dev/",
        "note": "Community index of coding-agent desktop pets.",
    },
    {
        "id": "codexpets-net",
        "name": "CodexPets.net",
        "home": "https://codexpets.net/gallery",
        "note": "Community gallery of downloadable Codex pet packages.",
    },
    {
        "id": "codex-pets-org",
        "name": "Codex-Pets.org",
        "home": "https://codex-pets.org/pets/",
        "note": "Source-linked directory of Codex pets.",
    },
    {
        "id": "codexpets-app",
        "name": "CodexPets.app",
        "home": "https://www.codexpets.app/",
        "note": "Community shelf of animated Codex pets.",
    },
    {
        "id": "codingpets",
        "name": "Coding Pets",
        "home": "https://codingpets.com/",
        "note": "Community gallery of free animated Codex pets.",
    },
]

CODEX_PETS_ORG_CATEGORY_LABELS = {
    "animals-pets": "Animals & Pets",
    "people-characters": "People & Characters",
    "creatures-fantasy": "Creatures & Fantasy",
    "objects": "Objects",
    "robots-ai": "Robots & AI",
    "anime-games": "Anime & Games",
    "other": "Other",
}

CODEX_PETS_ORG_IGNORED_TAGS = {
    "codex pet",
    "spritesheet",
    "codex pets net",
}

CODEX_PETS_APP_FIREBASE = {
    "project": "codexpets",
    "api_key": "AIzaSyDzPfud3bU5XGGsiY8Rgt6LQAj2czFawBM",
}


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def configure_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def reset_connections(session: requests.Session) -> None:
    """Drop possibly stale keep-alive sockets after a network error."""
    try:
        session.close()
    except Exception:
        pass


def request_with_retries(
    session: requests.Session,
    method: str,
    url: str,
    *,
    attempts: int = 5,
    timeout: int = 30,
    **kwargs: Any,
) -> requests.Response:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            response = session.request(method, url, timeout=timeout, **kwargs)
            if response.status_code >= 500 or response.status_code == 429:
                raise requests.HTTPError(f"HTTP {response.status_code}", response=response)
            return response
        except (requests.RequestException, OSError) as exc:
            last_error = exc
            if attempt == attempts:
                break
            delay = min(2**attempt, 15)
            log(f"  retry {attempt}/{attempts - 1} for {url} ({exc}); sleeping {delay}s")
            time.sleep(delay)
            reset_connections(session)
    raise RuntimeError(f"Request failed: {url}: {last_error}")


def category(group: str, name: str) -> str:
    return f"{group}: {name}"


def dedupe_categories(items: list[str]) -> list[str]:
    """Deduplicate categories and keep only the top-level Category bucket."""
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if not item:
            continue
        group, sep, value = item.partition(": ")
        if sep and group == "Category" and "/" in value:
            item = category(group, value.split("/", 1)[0].strip())
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def extract_js_object(html: str, marker: str) -> dict[str, Any]:
    """Extract a balanced JSON object that follows `marker` in a script tag."""
    start = html.find(marker)
    if start < 0:
        raise ValueError(f"marker not found: {marker}")
    brace = html.find("{", start + len(marker))
    if brace < 0:
        raise ValueError(f"object start not found after: {marker}")
    end = find_balanced(html, brace, "{", "}")
    return json.loads(html[brace:end])


def find_balanced(text: str, start: int, open_ch: str, close_ch: str) -> int:
    """Return index right after the matching closing character."""
    depth = 0
    in_string: str | None = None
    escaped = False
    i = start
    while i < len(text):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_string:
                in_string = None
        else:
            if ch in "\"'`":
                in_string = ch
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return i + 1
        i += 1
    raise ValueError("unbalanced expression")


# --------------------------------------------------------------------------- #
# Minimal JavaScript literal parser (for data embedded in bundled chunks)
# --------------------------------------------------------------------------- #
class JSLiteralParser:
    SIMPLE_ESCAPES = {
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "b": "\b",
        "f": "\f",
        "v": "\v",
        "0": "\0",
        "\\": "\\",
        "/": "/",
        "'": "'",
        '"': '"',
    }

    def __init__(self, text: str, pos: int = 0) -> None:
        self.text = text
        self.pos = pos

    def skip_ws(self) -> None:
        while self.pos < len(self.text) and self.text[self.pos] in " \t\r\n":
            self.pos += 1

    def parse(self) -> Any:
        self.skip_ws()
        if self.pos >= len(self.text):
            raise ValueError("unexpected end of literal")
        ch = self.text[self.pos]
        if ch == "{":
            return self.parse_object()
        if ch == "[":
            return self.parse_array()
        if ch in "\"'`":
            return self.parse_string()
        return self.parse_primitive()

    def parse_object(self) -> dict[str, Any]:
        self.pos += 1  # {
        result: dict[str, Any] = {}
        while True:
            self.skip_ws()
            if self.pos >= len(self.text):
                raise ValueError("unterminated object")
            if self.text[self.pos] == "}":
                self.pos += 1
                return result
            if self.text[self.pos] in "\"'`":
                key = self.parse_string()
            else:
                start = self.pos
                while self.pos < len(self.text) and self.text[self.pos] not in ":,}":
                    self.pos += 1
                key = self.text[start : self.pos].strip()
            self.skip_ws()
            if self.pos >= len(self.text) or self.text[self.pos] != ":":
                raise ValueError(f"expected ':' at {self.pos}")
            self.pos += 1
            result[key] = self.parse()
            self.skip_ws()
            if self.pos < len(self.text) and self.text[self.pos] == ",":
                self.pos += 1
                continue
            if self.pos < len(self.text) and self.text[self.pos] == "}":
                self.pos += 1
                return result
            raise ValueError(f"expected ',' or '}}' at {self.pos}")

    def parse_array(self) -> list[Any]:
        self.pos += 1  # [
        result: list[Any] = []
        while True:
            self.skip_ws()
            if self.pos >= len(self.text):
                raise ValueError("unterminated array")
            if self.text[self.pos] == "]":
                self.pos += 1
                return result
            result.append(self.parse())
            self.skip_ws()
            if self.pos < len(self.text) and self.text[self.pos] == ",":
                self.pos += 1
                continue
            if self.pos < len(self.text) and self.text[self.pos] == "]":
                self.pos += 1
                return result
            raise ValueError(f"expected ',' or ']' at {self.pos}")

    def parse_string(self) -> str:
        quote = self.text[self.pos]
        self.pos += 1
        out: list[str] = []
        while self.pos < len(self.text):
            ch = self.text[self.pos]
            if ch == quote:
                self.pos += 1
                return "".join(out)
            if ch == "\\":
                self.pos += 1
                if self.pos >= len(self.text):
                    break
                esc = self.text[self.pos]
                if esc == "u":
                    code = int(self.text[self.pos + 1 : self.pos + 5], 16)
                    self.pos += 5
                    if 0xD800 <= code <= 0xDBFF and self.text[self.pos : self.pos + 2] == "\\u":
                        low = int(self.text[self.pos + 2 : self.pos + 6], 16)
                        if 0xDC00 <= low <= 0xDFFF:
                            code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)
                            self.pos += 6
                    out.append(chr(code))
                elif esc == "x":
                    out.append(chr(int(self.text[self.pos + 1 : self.pos + 3], 16)))
                    self.pos += 3
                elif esc == "\n":
                    self.pos += 1
                else:
                    out.append(self.SIMPLE_ESCAPES.get(esc, esc))
                    self.pos += 1
                continue
            out.append(ch)
            self.pos += 1
        raise ValueError("unterminated string")

    def parse_primitive(self) -> Any:
        start = self.pos
        while self.pos < len(self.text) and self.text[self.pos] not in ",}] \t\r\n":
            self.pos += 1
        token = self.text[start : self.pos]
        if token in ("true", "!0"):
            return True
        if token in ("false", "!1"):
            return False
        if token in ("null", "undefined"):
            return None
        try:
            if any(c in token for c in ".eE"):
                return float(token)
            return int(token)
        except ValueError:
            return token


def extract_next_flight(html: str) -> str:
    """Decode and concatenate Next.js RSC flight chunks from a page."""
    decoder = json.JSONDecoder()
    parts: list[str] = []
    for match in re.finditer(
        r'self\.__next_f\.push\(\[1,("(?:\\.|[^"\\])*")\]\)', html, re.S
    ):
        try:
            parts.append(decoder.decode(match.group(1)))
        except Exception:
            continue
    return "".join(parts)


def extract_flight_objects(flight: str, marker: str) -> list[dict[str, Any]]:
    """Extract JSON objects that follow `marker` inside a decoded flight payload."""
    decoder = json.JSONDecoder()
    objects: list[dict[str, Any]] = []
    pos = 0
    while True:
        index = flight.find(marker, pos)
        if index < 0:
            break
        try:
            value, end = decoder.raw_decode(flight, index + len(marker))
        except json.JSONDecodeError:
            pos = index + len(marker)
            continue
        if isinstance(value, dict):
            objects.append(value)
        pos = end
    return objects


# --------------------------------------------------------------------------- #
# petscodex.com
# --------------------------------------------------------------------------- #
def build_petscodex_categories(raw: list[dict[str, Any]]) -> dict[str, str]:
    """Map category slug -> full path such as 'Anime / One Piece'."""
    by_parent: dict[Any, list[dict[str, Any]]] = {}
    for node in raw:
        by_parent.setdefault(node.get("parent_id"), []).append(node)

    paths: dict[str, str] = {}

    def walk(nodes: list[dict[str, Any]], prefix: list[str]) -> None:
        for node in nodes:
            name = node.get("name_en") or node.get("name") or node.get("slug")
            chain = prefix + [str(name)]
            slug = node.get("slug")
            if slug:
                paths[slug] = " / ".join(chain)
            children = node.get("children") or []
            walk(children, chain)

    walk(by_parent.get(None, []), [])
    return paths


def scrape_petscodex(session: requests.Session, timeout: int) -> list[dict[str, Any]]:
    base = "https://petscodex.com"
    response = request_with_retries(session, "GET", f"{base}/", timeout=timeout)
    response.raise_for_status()
    html = response.text

    home_data: dict[str, Any] = {}
    try:
        home_data = extract_js_object(html, "window.PetsCodexHome = ")
    except Exception as exc:  # pragma: no cover - keep going if markup changes
        log(f"  warning: could not parse PetsCodexHome ({exc})")

    category_paths = build_petscodex_categories(home_data.get("categories") or [])

    match = re.search(
        r'<script id="catalogAccessData" type="application/json">(.*?)</script>',
        html,
        re.S,
    )
    if not match:
        raise ValueError("petscodex: catalogAccessData not found")
    cred = json.loads(match.group(1))

    api_headers = {
        **HEADERS,
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Origin": base,
        "Referer": f"{base}/",
        "X-Pets-Locale": "en",
        "X-CSRF-Token": cred.get("csrf", ""),
    }

    def renew_cursor(current_cursor: str | None) -> str | None:
        renew_response = request_with_retries(
            session,
            "POST",
            f"{base}/catalog-access.php",
            json={"access": cred.get("access"), "cursor": current_cursor},
            headers=api_headers,
            timeout=timeout,
            attempts=6,
        )
        if not renew_response.ok:
            raise RuntimeError(
                f"petscodex: catalog-access renewal failed ({renew_response.status_code})"
            )
        fresh = renew_response.json()
        if fresh.get("access"):
            cred["access"] = fresh["access"]
        if fresh.get("csrf"):
            cred["csrf"] = fresh["csrf"]
            api_headers["X-CSRF-Token"] = cred["csrf"]
        return fresh.get("cursor")

    def fetch_page(offset: int, cursor: str | None) -> dict[str, Any]:
        payload = {
            "q": "",
            "category": "all",
            "view": "all",
            "sort": "popular",
            "favorites": [],
            "offset": offset,
            "limit": 16,
            "access": cred.get("access"),
            "cursor": cursor if offset else None,
        }
        for attempt in range(1, 9):
            try:
                response = session.post(
                    f"{base}/pet-list.php",
                    json=payload,
                    headers=api_headers,
                    timeout=timeout,
                )
            except (requests.RequestException, OSError) as exc:
                if attempt == 8:
                    raise
                wait = min(2**attempt, 10)
                log(f"  petscodex network error ({exc}); retrying in {wait}s")
                time.sleep(wait)
                reset_connections(session)
                continue
            if response.status_code == 429:
                wait = min(60, int(response.headers.get("Retry-After") or 3))
                log(f"  petscodex rate limited; sleeping {wait}s")
                time.sleep(wait)
                continue
            if response.status_code == 403:
                log("  petscodex access token expired; renewing")
                payload["cursor"] = renew_cursor(payload["cursor"])
                payload["access"] = cred.get("access")
                continue
            response.raise_for_status()
            return response.json()
        raise RuntimeError("petscodex: pet-list.php kept failing")

    pets: list[dict[str, Any]] = []
    seen: set[str] = set()
    offset = 0
    cursor: str | None = None
    total: int | None = None

    while True:
        page = fetch_page(offset, cursor)
        items = page.get("items") or []
        if total is None:
            total = page.get("total")
        for item in items:
            slug = item.get("slug") or ""
            if not slug or slug in seen:
                continue
            seen.add(slug)
            sprite = urljoin(base, item.get("previewUrl") or "")
            preview = urljoin(
                base, item.get("cardPreviewUrl") or item.get("previewUrl") or ""
            )
            page_url = urljoin(base, item.get("detailUrl") or f"/pets/{slug}")

            cats: list[str] = []
            slugs = item.get("categorySlugs") or []
            names = item.get("categoryNames") or []
            if slugs:
                for index, cat_slug in enumerate(slugs):
                    path = category_paths.get(cat_slug)
                    if not path and index < len(names):
                        path = str(names[index])
                    if path:
                        cats.append(category("Category", path))
            elif names:
                for name in names:
                    cats.append(category("Category", str(name)))

            pets.append(
                {
                    "source": "petscodex",
                    "name": item.get("name") or slug,
                    "sprite": sprite,
                    "preview": preview,
                    "url": page_url,
                    "categories": dedupe_categories(cats),
                }
            )

        next_offset = page.get("nextOffset")
        next_cursor = page.get("nextCursor")
        log(
            f"  petscodex: {len(pets)}/{total or '?'} "
            f"(page offset {offset})"
        )
        if not items or next_offset is None or next_cursor is None:
            break
        if total is not None and next_offset >= total:
            break
        offset = int(next_offset)
        cursor = next_cursor
        time.sleep(0.06)

    log(f"  petscodex: collected {len(pets)} pets")
    return pets


# --------------------------------------------------------------------------- #
# codexpets.org
# --------------------------------------------------------------------------- #
def scrape_codexpets_org(session: requests.Session, timeout: int) -> list[dict[str, Any]]:
    base = "https://codexpets.org"
    response = request_with_retries(session, "GET", f"{base}/gallery", timeout=timeout)
    response.raise_for_status()
    html = response.text

    script_paths = sorted(
        set(re.findall(r'src="(/_next/static/[^"]+\.js)"', html))
    )
    if not script_paths:
        raise ValueError("codexpets.org: no Next.js chunks found")

    def fetch_chunk(path: str) -> str:
        chunk = request_with_retries(session, "GET", base + path, timeout=timeout)
        chunk.raise_for_status()
        return chunk.text

    with ThreadPoolExecutor(max_workers=6) as pool:
        chunks = list(pool.map(fetch_chunk, script_paths))

    pet_array: list[dict[str, Any]] | None = None
    for chunk in chunks:
        marker = chunk.find('spritesheetPath:"/pets/')
        if marker < 0:
            continue
        start = chunk.rfind("=[", 0, marker)
        if start < 0:
            continue
        try:
            parser = JSLiteralParser(chunk, start + 1)
            value = parser.parse()
        except Exception as exc:
            log(f"  warning: codexpets.org chunk parse failed ({exc})")
            continue
        if isinstance(value, list) and value and isinstance(value[0], dict):
            if any("spritesheetPath" in item for item in value):
                pet_array = value
                break

    if not pet_array:
        raise ValueError("codexpets.org: pet catalog array not found in chunks")

    pets: list[dict[str, Any]] = []
    for item in pet_array:
        slug = item.get("id")
        if not slug:
            continue
        sprite_path = item.get("spritesheetPath") or f"/pets/{slug}/spritesheet.webp"
        preview_path = item.get("previewSpritesheetPath") or sprite_path
        cats: list[str] = []
        if item.get("kind"):
            cats.append(category("Kind", str(item["kind"])))
        for tag in item.get("tags") or []:
            cats.append(category("Tag", str(tag)))
        pets.append(
            {
                "source": "codexpets-org",
                "name": item.get("displayName") or slug,
                "sprite": urljoin(base, sprite_path),
                "preview": urljoin(base, preview_path),
                "url": f"{base}/pets/{slug}",
                "categories": dedupe_categories(cats),
            }
        )

    log(f"  codexpets.org: collected {len(pets)} pets")
    return pets


# --------------------------------------------------------------------------- #
# petdex.dev
# --------------------------------------------------------------------------- #
def scrape_petdex(session: requests.Session, timeout: int) -> list[dict[str, Any]]:
    base = "https://petdex.dev"
    api = f"{base}/api/pets/search"
    pets: list[dict[str, Any]] = []
    seen: set[str] = set()
    cursor: str | None = None

    while True:
        params: dict[str, Any] = {
            "limit": 60,
            "sort": "installed",
            "includeMeta": 0,
        }
        if cursor:
            params["cursor"] = cursor
        response = request_with_retries(
            session,
            "GET",
            api,
            params=params,
            headers={**HEADERS, "Accept": "application/json"},
            timeout=timeout,
            attempts=8,
        )
        response.raise_for_status()
        payload = response.json()
        batch = payload.get("pets") or []
        for item in batch:
            slug = item.get("slug")
            if not slug or slug in seen:
                continue
            seen.add(slug)
            sprite = item.get("spritesheetPath")
            if not sprite:
                continue
            cats: list[str] = []
            if item.get("kind"):
                cats.append(category("Kind", str(item["kind"])))
            for vibe in item.get("vibes") or []:
                cats.append(category("Vibe", str(vibe)))
            for tag in item.get("tags") or []:
                cats.append(category("Tag", str(tag)))
            pets.append(
                {
                    "source": "petdex",
                    "name": item.get("displayName") or slug,
                    "sprite": sprite,
                    "preview": f"https://assets.petdex.dev/pets/{slug}/preview.webp",
                    "url": f"{base}/pets/{slug}",
                    "categories": dedupe_categories(cats),
                }
            )

        next_cursor = payload.get("nextCursor")
        log(f"  petdex: {len(pets)} pets (cursor {cursor or 0})")
        if not batch or not next_cursor or next_cursor == cursor:
            break
        cursor = str(next_cursor)
        time.sleep(0.05)

    log(f"  petdex: collected {len(pets)} pets")
    return pets


# --------------------------------------------------------------------------- #
# codex-pets.net
# --------------------------------------------------------------------------- #
def scrape_codex_pets_net(session: requests.Session, timeout: int) -> list[dict[str, Any]]:
    base = "https://codex-pets.net"
    api = f"{base}/api/pets"
    pets: list[dict[str, Any]] = []
    seen: set[str] = set()
    page = 1
    total: int | None = None
    total_pages: int | None = None

    while True:
        response = request_with_retries(
            session,
            "GET",
            api,
            params={"page": page, "pageSize": 60, "sort": "popular"},
            headers={**HEADERS, "Accept": "application/json"},
            timeout=timeout,
            attempts=7,
        )
        response.raise_for_status()
        payload = response.json()
        batch = payload.get("pets") or []
        if total is None:
            total = payload.get("total")
            total_pages = payload.get("totalPages")

        for item in batch:
            pet_id = item.get("id")
            if not pet_id or pet_id in seen:
                continue
            sprite = item.get("spritesheetUrl")
            if not sprite:
                continue
            seen.add(pet_id)

            cats: list[str] = []
            if item.get("kind"):
                cats.append(category("Kind", str(item["kind"])))
            for tag in item.get("tags") or []:
                cats.append(category("Tag", str(tag)))

            pets.append(
                {
                    "source": "codex-pets-net",
                    "name": item.get("displayName") or pet_id,
                    "sprite": urljoin(base, sprite),
                    # poster.webp is a ready-made 192x208 single frame.
                    "preview": urljoin(
                        base, item.get("posterUrl") or item.get("previewUrl") or sprite
                    ),
                    # The site uses a hash router for pet detail pages.
                    "url": f"{base}/#/pets/{pet_id}",
                    "categories": dedupe_categories(cats),
                }
            )

        log(f"  codex-pets.net: {len(pets)}/{total or '?'} (page {page})")
        if not batch:
            break
        if total_pages is not None and page >= int(total_pages):
            break
        if total is not None and len(pets) >= total:
            break
        page += 1
        time.sleep(0.08)

    log(f"  codex-pets.net: collected {len(pets)} pets")
    return pets


# --------------------------------------------------------------------------- #
# codexpets.net
# --------------------------------------------------------------------------- #
def scrape_codexpets_net(session: requests.Session, timeout: int) -> list[dict[str, Any]]:
    base = "https://codexpets.net"
    pets: list[dict[str, Any]] = []
    seen: set[str] = set()
    page = 1
    total_pages: int | None = None

    while True:
        response = request_with_retries(
            session,
            "GET",
            f"{base}/gallery",
            params={"page": page} if page > 1 else None,
            timeout=timeout,
            attempts=6,
        )
        response.raise_for_status()
        html = response.content.decode("utf-8", "replace")

        if total_pages is None:
            page_numbers = [
                int(value)
                for value in re.findall(r'/gallery\?page=(\d+)', html)
            ]
            if page_numbers:
                total_pages = max(page_numbers)

        flight = extract_next_flight(html)
        batch = extract_flight_objects(flight, '"pet":')
        if not batch:
            break

        for item in batch:
            slug = item.get("slug") or item.get("key")
            if not slug or slug in seen:
                continue
            sprite = item.get("spritesheetUrl")
            if not sprite:
                continue
            seen.add(slug)

            cats = [
                category("Tag", str(tag).strip())
                for tag in (item.get("tags") or [])
                if str(tag).strip()
            ]
            detail = item.get("detailHref") or f"/gallery/{slug}"
            pets.append(
                {
                    "source": "codexpets-net",
                    "name": item.get("name") or slug,
                    "sprite": urljoin(base, sprite),
                    "preview": urljoin(base, sprite),
                    "url": urljoin(base, detail),
                    "categories": dedupe_categories(cats),
                }
            )

        log(
            f"  codexpets.net: {len(pets)}"
            f"/{total_pages or '?'} pages (page {page})"
        )
        if total_pages is not None and page >= total_pages:
            break
        if page >= 500:
            break
        page += 1
        time.sleep(0.08)

    log(f"  codexpets.net: collected {len(pets)} pets")
    return pets


# --------------------------------------------------------------------------- #
# codex-pets.org
# --------------------------------------------------------------------------- #
def scrape_codex_pets_org(session: requests.Session, timeout: int) -> list[dict[str, Any]]:
    base = "https://codex-pets.org"
    response = request_with_retries(session, "GET", f"{base}/pets/", timeout=timeout)
    response.raise_for_status()
    html = response.content.decode("utf-8", "replace")

    script_match = re.search(r'src="(/assets/index-[^"]+\.js)"', html)
    if not script_match:
        script_match = re.search(r'src="([^"]+\.js)"', html)
    if not script_match:
        raise ValueError("codex-pets.org: main JS bundle not found")

    chunk = request_with_retries(
        session, "GET", urljoin(base, script_match.group(1)), timeout=timeout, attempts=6
    )
    chunk.raise_for_status()
    js = chunk.content.decode("utf-8", "replace")

    marker = "source-linked-overlap-pet-runtime-catalog"
    marker_index = js.find(marker)
    if marker_index < 0:
        raise ValueError("codex-pets.org: catalog marker not found in bundle")
    pets_index = js.find("pets:[", marker_index)
    if pets_index < 0:
        raise ValueError("codex-pets.org: catalog pets array not found")
    start = js.find("[", pets_index)
    catalog = JSLiteralParser(js, start).parse()
    if not isinstance(catalog, list):
        raise ValueError("codex-pets.org: catalog payload is not a list")

    pets: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in catalog:
        if not isinstance(item, dict):
            continue
        slug = item.get("slug")
        if not slug or slug in seen:
            continue
        sprite = item.get("image_url") or item.get("previewImage")
        if not sprite:
            continue
        seen.add(slug)

        cats: list[str] = []
        for category_id in item.get("categories") or []:
            key = str(category_id)
            cats.append(
                category("Category", CODEX_PETS_ORG_CATEGORY_LABELS.get(key, key))
            )
        species = str(item.get("species") or "").strip()
        if species:
            cats.append(category("Kind", species))
        for tag in item.get("tags") or []:
            value = str(tag).strip()
            if not value:
                continue
            folded = value.casefold()
            if folded in CODEX_PETS_ORG_IGNORED_TAGS:
                continue
            if species and folded == species.casefold():
                continue
            cats.append(category("Tag", value))

        detail = item.get("route") or f"/pets/{slug}/"
        preview = item.get("previewImage") or sprite
        pets.append(
            {
                "source": "codex-pets-org",
                "name": item.get("name") or slug,
                "sprite": urljoin(base, str(sprite)),
                "preview": urljoin(base, str(preview)),
                "url": urljoin(base, str(detail)),
                "categories": dedupe_categories(cats),
            }
        )

    log(f"  codex-pets.org: collected {len(pets)} pets")
    return pets


# --------------------------------------------------------------------------- #
# codexpets.app
# --------------------------------------------------------------------------- #
def firestore_value(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    if "stringValue" in value:
        return value["stringValue"]
    if "integerValue" in value:
        return int(value["integerValue"])
    if "doubleValue" in value:
        return float(value["doubleValue"])
    if "booleanValue" in value:
        return bool(value["booleanValue"])
    if "nullValue" in value:
        return None
    if "timestampValue" in value:
        return value["timestampValue"]
    if "arrayValue" in value:
        return [
            firestore_value(item)
            for item in (value["arrayValue"].get("values") or [])
        ]
    if "mapValue" in value:
        return {
            key: firestore_value(item)
            for key, item in (value["mapValue"].get("fields") or {}).items()
        }
    return None


def scrape_codexpets_app(session: requests.Session, timeout: int) -> list[dict[str, Any]]:
    base = "https://www.codexpets.app"
    project = CODEX_PETS_APP_FIREBASE["project"]
    api_key = CODEX_PETS_APP_FIREBASE["api_key"]
    query_url = (
        f"https://firestore.googleapis.com/v1/projects/{project}"
        "/databases/(default)/documents:runQuery"
    )

    pets: list[dict[str, Any]] = []
    seen: set[str] = set()
    seen_slugs: set[str] = set()
    seen_urls: set[str] = set()
    offset = 0
    limit = 300

    while True:
        body = {
            "structuredQuery": {
                "from": [{"collectionId": "pets"}],
                "where": {
                    "fieldFilter": {
                        "field": {"fieldPath": "status"},
                        "op": "EQUAL",
                        "value": {"stringValue": "approved"},
                    }
                },
                "offset": offset,
                "limit": limit,
            }
        }
        response = request_with_retries(
            session,
            "POST",
            query_url,
            params={"key": api_key},
            json=body,
            headers={**HEADERS, "Accept": "application/json"},
            timeout=timeout,
            attempts=6,
        )
        if response.status_code != 200:
            raise RuntimeError(
                f"codexpets.app: Firestore query failed ({response.status_code})"
            )
        rows = response.json()
        docs = [
            row["document"]
            for row in rows
            if isinstance(row, dict) and row.get("document")
        ]
        if not docs:
            break

        for doc in docs:
            fields = {
                key: firestore_value(value)
                for key, value in (doc.get("fields") or {}).items()
            }
            doc_id = str(doc.get("name", "")).rsplit("/", 1)[-1]
            pet_id = str(fields.get("id") or doc_id)
            if not pet_id or pet_id in seen:
                continue
            sprite = fields.get("spritesheetUrl")
            if not sprite:
                continue
            seen.add(pet_id)

            slug = str(fields.get("slug") or pet_id)
            # Keep detail URLs unique when two records share a slug.
            url_slug = slug if slug not in seen_slugs else pet_id
            seen_slugs.add(slug)
            page_url = f"{base}/pets/{url_slug}"
            if page_url in seen_urls:
                page_url = f"{base}/pets/{pet_id}"
            seen_urls.add(page_url)

            cats = [
                category("Tag", str(tag).strip())
                for tag in (fields.get("tags") or [])
                if str(tag).strip()
            ]
            pets.append(
                {
                    "source": "codexpets-app",
                    "name": str(fields.get("displayName") or slug),
                    "sprite": str(sprite),
                    "preview": str(sprite),
                    "url": page_url,
                    "categories": dedupe_categories(cats),
                }
            )

        log(f"  codexpets.app: {len(pets)} pets (offset {offset})")
        if len(docs) < limit:
            break
        offset += len(docs)
        if offset > 5000:
            break
        time.sleep(0.05)

    log(f"  codexpets.app: collected {len(pets)} pets")
    return pets


# --------------------------------------------------------------------------- #
# codingpets.com
# --------------------------------------------------------------------------- #
def scrape_codingpets(session: requests.Session, timeout: int) -> list[dict[str, Any]]:
    base = "https://codingpets.com"
    home = request_with_retries(session, "GET", f"{base}/", timeout=timeout, attempts=6)
    home.raise_for_status()
    html = home.content.decode("utf-8", "replace")

    match = re.search(r"https://([a-z0-9-]+\.convex\.cloud)", html)
    if not match:
        raise ValueError("codingpets.com: Convex deployment URL not found")
    convex_base = f"https://{match.group(1)}"

    response = request_with_retries(
        session,
        "POST",
        f"{convex_base}/api/query",
        json={"path": "pets:list", "args": {}, "format": "json"},
        headers={**HEADERS, "Accept": "application/json"},
        timeout=timeout,
        attempts=6,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise RuntimeError(
            f"codingpets.com: Convex query failed ({payload.get('status') if isinstance(payload, dict) else 'invalid response'})"
        )
    items = payload.get("value")
    if not isinstance(items, list):
        raise ValueError("codingpets.com: Convex pets:list payload is not a list")

    pets: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        slug = str(item.get("slug") or "").strip()
        if not slug or slug in seen:
            continue
        sprite = str(item.get("spritesheet_url") or "").strip()
        if not sprite:
            continue
        seen.add(slug)

        cats = [
            category("Tag", str(tag).strip())
            for tag in (item.get("tags") or [])
            if str(tag).strip()
        ]
        pets.append(
            {
                "source": "codingpets",
                "name": str(item.get("name") or slug).strip(),
                "sprite": sprite,
                "preview": sprite,
                "url": f"{base}/pets/{slug}",
                "categories": dedupe_categories(cats),
            }
        )

    log(f"  codingpets.com: collected {len(pets)} pets")
    return pets


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
SCRAPERS = {
    "petscodex": scrape_petscodex,
    "codex-pets-net": scrape_codex_pets_net,
    "codexpets-org": scrape_codexpets_org,
    "petdex": scrape_petdex,
    "codexpets-net": scrape_codexpets_net,
    "codex-pets-org": scrape_codex_pets_org,
    "codexpets-app": scrape_codexpets_app,
    "codingpets": scrape_codingpets,
}


def classify_status(error: str | None, count: int) -> str:
    if count and not error:
        return "ok"
    if not error:
        return "empty"
    lower = error.lower()
    if any(
        key in lower
        for key in ("timed out", "timeout", "connection", "unreachable", "ssl", "http 5")
    ):
        return "unreachable"
    return "error"


def pet_identity(pet: dict[str, Any]) -> tuple[str, str]:
    return (
        str(pet.get("source") or ""),
        str(pet.get("url") or pet.get("sprite") or pet.get("name") or ""),
    )


def main() -> int:
    configure_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"output JSON path (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--sources",
        default="all",
        help="comma separated source ids, or 'all' (default)",
    )
    parser.add_argument("--timeout", type=int, default=30, help="HTTP timeout seconds")
    args = parser.parse_args()

    requested = (
        [s["id"] for s in SOURCES]
        if args.sources == "all"
        else [s.strip() for s in args.sources.split(",") if s.strip()]
    )

    session = requests.Session()
    session.headers.update(HEADERS)

    existing_sources: dict[str, dict[str, Any]] = {}
    existing_pets: dict[str, list[dict[str, Any]]] = {}
    existing_keys: set[tuple[str, str]] = set()
    existing_loaded = False
    if args.output.exists():
        try:
            existing = json.loads(args.output.read_text(encoding="utf-8"))
            existing_sources = {
                s["id"]: s for s in existing.get("sources", []) if isinstance(s, dict) and s.get("id")
            }
            for pet in existing.get("pets", []):
                if isinstance(pet, dict) and pet.get("source"):
                    existing_pets.setdefault(pet["source"], []).append(pet)
                    existing_keys.add(pet_identity(pet))
            existing_loaded = True
        except Exception as exc:
            log(f"could not read existing output for merge ({exc}); ignoring")

    collected_pets: dict[str, list[dict[str, Any]]] = {}
    source_status: dict[str, dict[str, Any]] = {}

    for source in SOURCES:
        sid = source["id"]
        if sid not in requested:
            if sid in existing_sources:
                source_status[sid] = existing_sources[sid]
                collected_pets[sid] = existing_pets.get(sid, [])
            continue
        log(f"[{sid}] scraping {source['home']}")
        pets: list[dict[str, Any]] = []
        error: str | None = None
        source_attempts = 3
        for source_attempt in range(1, source_attempts + 1):
            try:
                pets = SCRAPERS[sid](session, args.timeout)
                error = None
                break
            except Exception as exc:
                error = str(exc)
                pets = []
                log(f"  {sid}: attempt {source_attempt}/{source_attempts} failed – {error}")
                if source_attempt < source_attempts:
                    delay = 20 * source_attempt
                    log(f"  {sid}: retrying whole source in {delay}s")
                    time.sleep(delay)
                    reset_connections(session)
        if existing_loaded:
            # Pets absent from a previous output are flagged as newly added so
            # the docs page can highlight them and count them for this update.
            # Non-matching leftovers keep their previous flag only when a
            # source is skipped (partial scrape), handled in the loop above.
            marked: list[dict[str, Any]] = []
            for pet in pets:
                if pet_identity(pet) in existing_keys:
                    if "isNew" in pet:
                        pet = {k: v for k, v in pet.items() if k != "isNew"}
                else:
                    pet = {**pet, "isNew": True}
                marked.append(pet)
            pets = marked
        collected_pets[sid] = pets
        source_status[sid] = {
            **source,
            "count": len(pets),
            "status": classify_status(error, len(pets)),
            **({"error": error} if error else {}),
        }

    sources_out = [source_status[s["id"]] for s in SOURCES if s["id"] in source_status]
    all_pets = [
        pet
        for s in SOURCES
        for pet in collected_pets.get(s["id"], [])
    ]
    new_count = sum(1 for pet in all_pets if pet.get("isNew"))
    output = {
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "totalCount": len(all_pets),
        "newCount": new_count,
        "sources": sources_out,
        "pets": all_pets,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(output, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    log(f"Wrote {len(all_pets)} pets to {args.output} ({new_count} new)")
    for source in sources_out:
        status = source["status"]
        extra = f" – {source['error']}" if source.get("error") else ""
        log(f"  {source['id']}: {source['count']} ({status}{extra})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
