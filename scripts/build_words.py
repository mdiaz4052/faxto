#!/usr/bin/env python3
"""Turn the words/ folder into catalog/words.json.

Each release has one file, words/<slug>.md, holding everything Apple cannot
know: the one-line description, the story and the lyrics. This script reads
those files and writes them out as one JSON file for the site to load.

It also starts a words file for any release in the catalog that has none, so
a new release always has a place waiting for its words.

A words file looks like this:

    ---
    line: One sentence that sits under the title.
    home_line: An optional second sentence.
    ---

    # Title (for your eyes only; the real title comes from the catalog)

    ## Story

    A paragraph.

    Another paragraph.

    ## Lyrics

    ```text
    first line
    second line

    next stanza
    ```

An album repeats a "### 01 Track name" heading and a ``` block per track.
"Historia" and "Letra" work in place of "Story" and "Lyrics".

Standard library only. Run it with:  python scripts/build_words.py
Add --check to see what would change without writing anything.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SCHEMA = 1
SECTIONS = {
    "story": "story", "historia": "story",
    "lyrics": "lyrics", "letra": "lyrics", "letras": "lyrics",
}
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_words(text: str) -> dict:
    """Read one words file. Never raises: a muddled file just yields less."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    meta: dict = {}
    start = 0
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first is not None and lines[first].strip() == "---":
        for i in range(first + 1, len(lines)):
            if lines[i].strip() == "---":
                start = i + 1
                break
            if ":" in lines[i]:
                key, value = lines[i].split(":", 1)
                meta[key.strip().lower()] = _unquote(value)
        else:
            start = len(lines)  # an unclosed header swallows the file rather than leaking into the story

    story_lines: list = []
    lyrics: dict = {}
    titles: dict = {}
    section = None
    track = None
    fence = None
    in_comment = False

    def lyric_bucket() -> list:
        nonlocal track
        if track is None:
            track = 1
        return lyrics.setdefault(track, [])

    for line in lines[start:]:
        if fence:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = None
            elif section == "lyrics":
                lyric_bucket().append(line.rstrip())
            continue
        if in_comment:
            in_comment = "-->" not in line
            continue
        if line.lstrip().startswith("<!--"):
            in_comment = "-->" not in line
            continue
        opening = FENCE.match(line)
        if opening:
            fence = opening.group(1)
            continue
        heading = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if heading:
            level, label = len(heading.group(1)), heading.group(2).strip()
            if level == 2:
                section = SECTIONS.get(label.lower())
                track = None
            elif level == 3 and section == "lyrics":
                numbered = re.match(r"^(\d+)[.)]?\s*(.*)$", label)
                if numbered:
                    track, name = int(numbered.group(1)), numbered.group(2).strip()
                else:
                    track, name = max(lyrics, default=0) + 1, label
                lyrics.setdefault(track, [])
                if name:
                    titles[track] = name
            continue
        if section == "story":
            story_lines.append(line.strip())
        elif section == "lyrics":
            lyric_bucket().append(line.rstrip())

    paragraphs = [" ".join(chunk.split()) for chunk in re.split(r"\n\s*\n", "\n".join(story_lines))]
    cleaned = {}
    for number, body in lyrics.items():
        body_text = "\n".join(body).strip("\n")
        body_text = re.sub(r"\n{3,}", "\n\n", body_text)
        if body_text.strip():
            cleaned[str(number)] = body_text
    return {
        "line": meta.get("line", ""),
        "home_line": meta.get("home_line", ""),
        "story": [p for p in paragraphs if p],
        "lyrics": dict(sorted(cleaned.items(), key=lambda item: int(item[0]))),
        "track_titles": {str(n): titles[n] for n in sorted(titles)},
    }


def stub(release: dict) -> str:
    """A blank words file for a release, with the track headings filled in."""
    title = release.get("title", release.get("slug", ""))
    tracks = release.get("tracks", [])
    out = [
        "---",
        "line:",
        "home_line:",
        "---",
        "",
        f"# {title}",
        "",
        "<!--",
        f'  Your words for "{title}".',
        "  line: one sentence that sits under the title. home_line is optional.",
        "  Write the story under Story, and paste the lyrics between the marks under Lyrics.",
        "  Commit the change and the site picks it up by itself.",
        "-->",
        "",
        "## Story",
        "",
        "## Lyrics",
        "",
    ]
    if len(tracks) > 1:
        for track in tracks:
            out += [f"### {int(track.get('number', 0)):02d} {track.get('title', '')}".rstrip(), "", "```text", "```", ""]
    else:
        out += ["```text", "```", ""]
    return "\n".join(out)


def build(root: Path, check: bool = False) -> tuple[dict, list, list]:
    """Return (words, releases that just got a new file, warnings)."""
    catalog = json.loads((root / "catalog" / "catalog.json").read_text(encoding="utf-8"))
    words_dir = root / "words"
    releases = {r["slug"]: r for r in catalog.get("releases", []) if r.get("slug")}
    created, warnings = [], []

    for slug, release in releases.items():
        path = words_dir / f"{slug}.md"
        if path.exists():
            continue
        created.append(release)
        if not check:
            words_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(stub(release), encoding="utf-8")

    out = {}
    paths = sorted(words_dir.glob("*.md")) if words_dir.exists() else []
    for path in paths:
        slug = path.stem
        if slug not in releases:
            warnings.append(f"words/{path.name} matches no release in the catalog")
        parsed = parse_words(path.read_text(encoding="utf-8"))
        count = len(releases.get(slug, {}).get("tracks", []))
        extra = [n for n in parsed["lyrics"] if count and int(n) > count]
        if extra:
            warnings.append(f"words/{path.name} has lyrics for track {', '.join(extra)}, but the release has {count}")
        out[slug] = parsed
    if check:
        for release in created:
            out.setdefault(release["slug"], parse_words(stub(release)))
    words = {"schema": SCHEMA, "releases": dict(sorted(out.items()))}
    return words, created, warnings


def dump(words: dict) -> str:
    return json.dumps(words, indent=2, ensure_ascii=False) + "\n"


def summary(words: dict, catalog_titles: dict, created: list, warnings: list, changed: bool, check: bool) -> str:
    lines = ["## Words", ""]
    if check:
        lines.append("Check only: nothing was written.")
    lines.append("The words changed." if changed else "No changes.")
    lines += ["", "| Release | Line | Story | Lyrics |", "|---|---|---|---|"]
    for slug, entry in words["releases"].items():
        lines.append(
            f"| {catalog_titles.get(slug, slug)} | {'yes' if entry['line'] else 'missing'} "
            f"| {len(entry['story'])} paragraph(s) | {len(entry['lyrics'])} track(s) |"
        )
    if created:
        lines += ["", "### New words files", ""] + [f"- words/{r['slug']}.md is waiting for {r.get('title', r['slug'])}" for r in created]
    if warnings:
        lines += ["", "### Worth a look", ""] + [f"- {w}" for w in warnings]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build catalog/words.json from the words/ folder.")
    parser.add_argument("--check", action="store_true", help="show what would change; write nothing")
    parser.add_argument("--new-list", help="write the releases that just got a words file to this path, one 'slug<TAB>title' per line")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]), help="repository root")
    args = parser.parse_args(argv)

    root = Path(args.root)
    if not (root / "catalog" / "catalog.json").exists():
        print("catalog/catalog.json is missing; run scripts/sync_catalog.py first", file=sys.stderr)
        return 1
    words, created, warnings = build(root, check=args.check)
    target = root / "catalog" / "words.json"
    before = target.read_text(encoding="utf-8") if target.exists() else ""
    after = dump(words)
    changed = after != before
    if changed and not args.check:
        target.write_text(after, encoding="utf-8")
    if args.new_list and not args.check:
        Path(args.new_list).write_text("".join(f"{r['slug']}\t{r.get('title', r['slug'])}\n" for r in created), encoding="utf-8")

    catalog = json.loads((root / "catalog" / "catalog.json").read_text(encoding="utf-8"))
    titles = {r["slug"]: r.get("title", r["slug"]) for r in catalog.get("releases", [])}
    report = summary(words, titles, created, warnings, changed, args.check)
    print(report)
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as handle:
            handle.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
