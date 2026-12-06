#!/usr/bin/env python3
"""Keep catalog/catalog.json in step with what FaXto has released.

Where the facts come from:
  * Apple's public catalog lookup: which releases exist, their dates, track
    lists, track lengths and cover art. No key or login needed.
  * LANDR smart-link pages: the address of each release on Spotify,
    YouTube Music, Amazon Music and Tidal.

What it writes:
  * catalog/catalog.json        one entry per release, newest first
  * catalog/covers/<slug>.jpg   cover art, fetched once per release

Rules it follows:
  * It never deletes a release. If Apple has a bad day and returns nothing,
    the run fails and the catalog is left exactly as it was.
  * It never overwrites a link with nothing. A smart-link page that cannot be
    read today leaves yesterday's links in place.
  * The output is deterministic, so a run with no news changes no files.

Standard library only. Run it with:  python scripts/sync_catalog.py
Add --check to see what would change without writing anything.
"""
from __future__ import annotations

import argparse
import base64
import datetime
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SCHEMA = 1
COVER_SIZE = 1200
USER_AGENT = "faxto-catalog-sync/1 (+https://faxto.music)"
APPLE_LOOKUP = "https://itunes.apple.com/lookup"
SMART_LINK_GUESS = "https://release.landr.com/{slug}"
# A release counts as fully linked once these are known; until then its
# smart-link page is read again on every run.
WANTED_LINKS = ("spotify", "youtube_music")
# Services often list a new release days apart, so a recent release has its
# smart-link page read on every run to pick up the late ones.
RECENT_DAYS = 45


class FetchError(Exception):
    """A page or API could not be read."""


# --------------------------------------------------------------------------
# Network
# --------------------------------------------------------------------------

def http_get(url: str, timeout: int = 30, retries: int = 3) -> bytes:
    """GET a URL over https, with a few patient retries."""
    if not url.lower().startswith("https://"):
        raise FetchError(f"refusing to fetch a non-https address: {url}")
    last: Exception | None = None
    for attempt in range(retries):
        request = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.8",
        })
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            last = error
            if error.code not in (429, 500, 502, 503, 504):
                break
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last = error
        time.sleep(2 * (attempt + 1))
    raise FetchError(f"{url}: {last}")


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def slugify(text: str) -> str:
    """'Nos Creemos Algo' -> 'nos-creemos-algo'. Accents are folded."""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
    return slug or "release"


def split_title(collection_name: str) -> tuple[str, str]:
    """Apple names singles 'Title - Single'. Return (title, kind)."""
    match = re.search(r"\s+-\s+(Single|EP)\s*$", collection_name)
    if not match:
        return collection_name.strip(), "album"
    return collection_name[: match.start()].strip(), match.group(1).lower()


def artwork_url(url: str, size: int = COVER_SIZE) -> str:
    """Turn Apple's 100px artwork address into a larger one."""
    return re.sub(r"/\d+x\d+[a-z]*(-\d+)?\.(jpg|jpeg|png|webp)$", f"/{size}x{size}bb.jpg", url)


def strip_query(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


# --------------------------------------------------------------------------
# Apple
# --------------------------------------------------------------------------

def apple_lookup(get, params: dict) -> list:
    url = APPLE_LOOKUP + "?" + urllib.parse.urlencode(params)
    try:
        data = json.loads(get(url).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as error:
        raise FetchError(f"Apple lookup did not return JSON: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise FetchError("Apple lookup returned an unexpected shape")
    return data["results"]


def _songs(results: list) -> list:
    return [r for r in results if r.get("wrapperType") == "track" and r.get("kind") == "song"]


def fetch_apple(get, artist_id: int, country: str, pause=time.sleep) -> tuple[list, dict]:
    """Return (albums, songs grouped by album id) for one artist."""
    base = {"id": artist_id, "country": country, "limit": 200}
    albums = [
        r for r in apple_lookup(get, {**base, "entity": "album"})
        if r.get("wrapperType") == "collection" and r.get("artistId") == artist_id
    ]
    if not albums:
        raise FetchError("Apple returned no releases for this artist")
    by_album: dict = {}
    for song in _songs(apple_lookup(get, {**base, "entity": "song"})):
        by_album.setdefault(song.get("collectionId"), []).append(song)
    # The artist-wide song list is capped; ask per album where it came up short.
    for album in albums:
        album_id = album.get("collectionId")
        if len(by_album.get(album_id, [])) >= int(album.get("trackCount") or 0):
            continue
        pause(3)
        try:
            songs = _songs(apple_lookup(get, {"id": album_id, "country": country, "entity": "song", "limit": 200}))
        except FetchError:
            continue
        if len(songs) > len(by_album.get(album_id, [])):
            by_album[album_id] = songs
    return albums, by_album


def release_from_apple(album: dict, songs: list) -> dict:
    title, kind = split_title(album.get("collectionName") or "")
    ordered = sorted(songs, key=lambda s: (s.get("discNumber") or 1, s.get("trackNumber") or 0, s.get("trackId") or 0))
    tracks = [
        {
            "number": index + 1,
            "title": song.get("trackName") or "",
            "duration_ms": int(song.get("trackTimeMillis") or 0),
            "apple_id": song.get("trackId"),
        }
        for index, song in enumerate(ordered)
    ]
    return {
        "title": title,
        "kind": kind,
        "date": (album.get("releaseDate") or "")[:10],
        "genre": album.get("primaryGenreName") or "",
        "tracks": tracks,
        "apple_id": album.get("collectionId"),
        "apple_url": strip_query(album.get("collectionViewUrl") or ""),
        "artwork": artwork_url(album.get("artworkUrl100") or ""),
    }


# --------------------------------------------------------------------------
# Smart links
# --------------------------------------------------------------------------

APPLE_HOSTS = {"music.apple.com", "geo.music.apple.com", "itunes.apple.com", "geo.itunes.apple.com"}
TIDAL_HOSTS = {"tidal.com", "www.tidal.com", "listen.tidal.com"}
DEEZER_HOSTS = {"deezer.com", "www.deezer.com"}


def classify(url: str):
    """Recognise a music-service address.

    Returns (service, clean_url, id, rank) or None. Lower rank is better:
    an album address beats a single-track address for the same service.
    """
    try:
        parts = urllib.parse.urlsplit(url.rstrip(".,;"))
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    path = parts.path
    query = urllib.parse.parse_qs(parts.query)
    if host == "open.spotify.com":
        m = re.match(r"^/(?:intl-[a-z]{2}/)?(album|track)/([A-Za-z0-9]{22})(?:/|$)", path)
        if m:
            return "spotify", f"https://open.spotify.com/{m.group(1)}/{m.group(2)}", m.group(2), 0 if m.group(1) == "album" else 1
    elif host in APPLE_HOSTS:
        m = re.match(r"^/([a-z]{2})/album/(?:[^/]+/)?(?:id)?(\d+)(?:/|$)", path)
        if m:
            return "apple", f"https://music.apple.com/{m.group(1)}/album/{m.group(2)}", int(m.group(2)), 0
    elif host == "music.youtube.com":
        if query.get("list"):
            playlist = query["list"][0]
            return "youtube_music", f"https://music.youtube.com/playlist?list={playlist}", playlist, 0
        if query.get("v"):
            video = query["v"][0]
            return "youtube_music", f"https://music.youtube.com/watch?v={video}", video, 1
    elif host.startswith("music.amazon."):
        m = re.match(r"^/albums/([A-Z0-9]{10})(?:/|$)", path)
        if m:
            return "amazon", f"https://{host}/albums/{m.group(1)}", m.group(1), 0
    elif host in TIDAL_HOSTS:
        m = re.match(r"^/(?:browse/)?(album|track)/(\d+)(?:/|$)", path)
        if m:
            return "tidal", f"https://tidal.com/{m.group(1)}/{m.group(2)}", m.group(2), 0 if m.group(1) == "album" else 1
    elif host in DEEZER_HOSTS:
        m = re.match(r"^/(?:[a-z]{2}/)?(album|track)/(\d+)(?:/|$)", path)
        if m:
            return "deezer", f"https://www.deezer.com/{m.group(1)}/{m.group(2)}", m.group(2), 0 if m.group(1) == "album" else 1
    return None


def decode_ffm_token(token: str) -> str | None:
    """Feature.fm hides each destination in a base64 JSON token; dig it out."""
    token = urllib.parse.unquote(token)
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    dest = data.get("destUrl") if isinstance(data, dict) else None
    return dest if isinstance(dest, str) else None


def extract_links(page: str) -> dict:
    """Find music-service addresses in a smart-link page.

    Handles both kinds LANDR has used: pages that link straight to each
    service (artists.landr.com) and pages that route through api.ffm.to with
    the destination packed in a token (release.landr.com).
    Returns {service: {"url": ..., "id": ...}}.
    """
    text = html.unescape(page).replace("\\/", "/").replace("\\u0026", "&")
    candidates = []
    for token in re.findall(r"api\.ffm\.to/sl/e/c/[^\s\"'<>?]+\?cd=([A-Za-z0-9_%\-]+)", text):
        dest = decode_ffm_token(token)
        if dest:
            candidates.append(dest)
    candidates += re.findall(r"https?://[^\s\"'<>\\)]+", text)
    best: dict = {}
    for url in candidates:
        hit = classify(url)
        if not hit:
            continue
        service, clean, ident, rank = hit
        if service not in best or rank < best[service][2]:
            best[service] = (clean, ident, rank)
    return {service: {"url": clean, "id": ident} for service, (clean, ident, rank) in best.items()}


def read_smart_link(get, url: str) -> dict:
    return extract_links(get(url).decode("utf-8", "replace"))


# --------------------------------------------------------------------------
# Building the catalog
# --------------------------------------------------------------------------

def unique_slug(title: str, date: str, apple_id, taken: set) -> str:
    slug = slugify(title)
    if slug in taken and date[:4]:
        slug = f"{slug}-{date[:4]}"
    if slug in taken:
        slug = f"{slug}-{apple_id}"
    return slug


def needs_links(release: dict, today: datetime.date) -> bool:
    links = release.get("links", {})
    if any(not links.get(service) for service in WANTED_LINKS):
        return True
    try:
        released = datetime.date.fromisoformat(release.get("date", ""))
    except ValueError:
        return False
    return (today - released).days <= RECENT_DAYS


def sync(existing: dict, sources: dict, get=http_get, pause=time.sleep, read_links: bool = True, today: datetime.date | None = None) -> tuple[dict, list, list]:
    """Return (new catalog, notes, warnings). Raises FetchError if Apple fails."""
    today = today or datetime.date.today()
    notes: list = []
    warnings: list = []
    artist_id = int(sources["apple_artist_id"])
    country = sources.get("country", "us")
    albums, songs_by_album = fetch_apple(get, artist_id, country, pause=pause)

    old_releases = [dict(r) for r in existing.get("releases", [])]
    old_by_apple = {r.get("ids", {}).get("apple"): r for r in old_releases if r.get("ids", {}).get("apple")}
    taken = {r["slug"] for r in old_releases if r.get("slug")}
    releases = []
    seen_apple = set()

    for album in albums:
        fresh = release_from_apple(album, songs_by_album.get(album.get("collectionId"), []))
        apple_id = fresh["apple_id"]
        if not apple_id or not fresh["title"]:
            continue
        seen_apple.add(apple_id)
        old = old_by_apple.get(apple_id)
        if old:
            release = dict(old)
        else:
            release = {"slug": unique_slug(fresh["title"], fresh["date"], apple_id, taken)}
            taken.add(release["slug"])
            notes.append(f"New release: {fresh['title']} ({fresh['date']})")
        tracks = fresh["tracks"] or release.get("tracks", [])
        if not fresh["tracks"]:
            warnings.append(f"{fresh['title']}: Apple listed no tracks this time; kept what was known")
        release.update({
            "title": fresh["title"],
            "kind": fresh["kind"],
            "date": fresh["date"],
            "genre": fresh["genre"],
            "duration_ms": sum(t.get("duration_ms", 0) for t in tracks),
            "tracks": tracks,
        })
        release["ids"] = {**release.get("ids", {}), "apple": apple_id}
        release["links"] = {**release.get("links", {}), "apple": fresh["apple_url"]}
        release["_artwork"] = fresh["artwork"]
        releases.append(release)

    for old in old_releases:
        if old.get("ids", {}).get("apple") not in seen_apple:
            warnings.append(f"{old.get('title')}: not in Apple's answer this time; kept as it was")
            releases.append(old)

    if read_links:
        explicit = sources.get("smart_links", {})
        for release in releases:
            if not needs_links(release, today):
                continue
            slug = release["slug"]
            given = explicit.get(slug) or release.get("links", {}).get("smart")
            url = given or SMART_LINK_GUESS.format(slug=slug)
            try:
                found = read_smart_link(get, url)
            except FetchError as error:
                if given:
                    warnings.append(f"{release['title']}: could not read {url} ({error})")
                continue
            apple_on_page = found.get("apple", {}).get("id")
            expected = release.get("ids", {}).get("apple")
            if apple_on_page and expected and apple_on_page != expected:
                warnings.append(f"{release['title']}: {url} points at a different Apple release; ignored")
                continue
            if not given and not apple_on_page:
                continue  # a guessed address must prove it is this release
            if not found:
                warnings.append(f"{release['title']}: no service links found on {url}")
                continue
            added = []
            for service, hit in sorted(found.items()):
                if service == "apple":
                    continue
                if release["links"].get(service) != hit["url"]:
                    added.append(service)
                release["links"][service] = hit["url"]
                release["ids"][service] = hit["id"]
            release["links"]["smart"] = url
            if added:
                notes.append(f"{release['title']}: links found for {', '.join(added)}")

    chronological = sorted(releases, key=lambda r: (r.get("date", ""), r.get("ids", {}).get("apple") or 0))
    for index, release in enumerate(chronological):
        release["number"] = index + 1
    newest_first = list(reversed(chronological))

    catalog = {
        "schema": SCHEMA,
        "artist": {
            "name": sources.get("artist", ""),
            "apple_id": artist_id,
        },
        "releases": newest_first,
    }
    return catalog, notes, warnings


# --------------------------------------------------------------------------
# Covers and files
# --------------------------------------------------------------------------

def ensure_cover(release: dict, root: Path, get=http_get) -> str | None:
    """Fetch the cover if it is missing or Apple changed it. Returns a note."""
    source = release.get("_artwork") or ""
    if not source:
        return None
    relative = f"catalog/covers/{release['slug']}.jpg"
    target = root / relative
    # Apple serves the same picture from several hosts; only the path matters.
    same_picture = urllib.parse.urlsplit(release.get("cover_source", "")).path == urllib.parse.urlsplit(source).path
    if target.exists() and same_picture:
        release["cover"] = relative
        return None
    host = urllib.parse.urlsplit(source).hostname or ""
    if not host.endswith(".mzstatic.com"):
        raise FetchError(f"unexpected artwork host: {host}")
    data = get(source)
    if len(data) < 5000 or data[:3] != b"\xff\xd8\xff":
        raise FetchError("artwork did not come back as a JPEG")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    release["cover"] = relative
    release["cover_source"] = source
    return f"{release['title']}: cover saved ({len(data) // 1024} KB)"


RELEASE_KEYS = ("slug", "number", "title", "kind", "date", "genre", "duration_ms", "cover", "cover_source", "tracks", "ids", "links")


def tidy(catalog: dict) -> dict:
    """Fixed key order and no scratch fields, so output is stable."""
    releases = []
    for release in catalog["releases"]:
        ordered = {key: release[key] for key in RELEASE_KEYS if key in release}
        for key in sorted(release):
            if key not in ordered and not key.startswith("_"):
                ordered[key] = release[key]
        ordered["ids"] = dict(sorted(ordered.get("ids", {}).items()))
        ordered["links"] = dict(sorted(ordered.get("links", {}).items()))
        releases.append(ordered)
    return {"schema": catalog["schema"], "artist": catalog["artist"], "releases": releases}


def dump(catalog: dict) -> str:
    return json.dumps(tidy(catalog), indent=2, ensure_ascii=False) + "\n"


def load_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def minutes(ms: int) -> str:
    seconds = round(ms / 1000)
    return f"{seconds // 60}:{seconds % 60:02d}"


def summary(catalog: dict, notes: list, warnings: list, changed: bool, check: bool) -> str:
    lines = ["## Catalog sync", ""]
    if check:
        lines.append("Check only: nothing was written.")
    lines.append("The catalog changed." if changed else "No changes.")
    lines.append("")
    lines += ["| # | Release | Kind | Date | Tracks | Length | Links |", "|---|---|---|---|---|---|---|"]
    for release in catalog["releases"]:
        services = ", ".join(k for k in sorted(release.get("links", {})) if k != "smart")
        lines.append(
            f"| {release.get('number', '')} | {release.get('title', '')} | {release.get('kind', '')} | {release.get('date', '')} "
            f"| {len(release.get('tracks', []))} | {minutes(release.get('duration_ms', 0))} | {services} |"
        )
    if notes:
        lines += ["", "### What happened", ""] + [f"- {note}" for note in notes]
    if warnings:
        lines += ["", "### Worth a look", ""] + [f"- {warning}" for warning in warnings]
    return "\n".join(lines) + "\n"


def main(argv=None, get=http_get, today: datetime.date | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync FaXto's catalog from Apple and LANDR.")
    parser.add_argument("--check", action="store_true", help="show what would change; write nothing")
    parser.add_argument("--no-links", action="store_true", help="skip reading smart-link pages")
    parser.add_argument("--no-covers", action="store_true", help="skip fetching cover art")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]), help="repository root")
    args = parser.parse_args(argv)

    root = Path(args.root)
    catalog_path = root / "catalog" / "catalog.json"
    sources = load_json(root / "catalog" / "sources.json", None)
    if not sources or not sources.get("apple_artist_id"):
        print("catalog/sources.json is missing or has no apple_artist_id", file=sys.stderr)
        return 1
    existing = load_json(catalog_path, {})
    before = catalog_path.read_text(encoding="utf-8") if catalog_path.exists() else ""

    try:
        catalog, notes, warnings = sync(existing, sources, get=get, read_links=not args.no_links, today=today)
    except FetchError as error:
        print(f"Apple could not be read, so nothing was changed: {error}", file=sys.stderr)
        return 1

    for release in catalog["releases"]:
        if args.check or args.no_covers:
            continue
        try:
            note = ensure_cover(release, root, get=get)
        except FetchError as error:
            warnings.append(f"{release['title']}: cover not fetched ({error})")
        else:
            if note:
                notes.append(note)

    after = dump(catalog)
    changed = after != before
    if changed and not args.check:
        catalog_path.parent.mkdir(parents=True, exist_ok=True)
        catalog_path.write_text(after, encoding="utf-8")

    report = summary(tidy(catalog), notes, warnings, changed, args.check)
    print(report)
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as handle:
            handle.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
