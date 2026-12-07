"""Tests for scripts/build_words.py. The words here are made up for the tests.

Run with:  python -m unittest discover -s tests -v
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import build_words as bw  # noqa: E402

SINGLE = """---
line: A short line: with a colon.
home_line: "Quoted, and kept without the quotes."
---

# Paper Boat

<!-- a note to self that must not leak
     ## Lyrics
     ``` -->

## Story

First paragraph, broken
across two lines.

Second paragraph.

## Lyrics

```text
row one
  row two keeps its indent
# not a heading in here
* nor a list, _nor_ emphasis

a new stanza
```
"""

ALBUM = """---
line: Seven of them.
---

## Letra

### 01 Opening

```
la la
```

### 02 Self-Checkout

~~~
beep

boop
~~~

### 04 Skipped One

```text
four
```

## Historia

Una sola frase.
"""

CATALOG = {
    "schema": 1,
    "artist": {"name": "Test Artist", "apple_id": 1},
    "releases": [
        {"slug": "paper-boat", "title": "Paper Boat", "kind": "single", "tracks": [{"number": 1, "title": "Paper Boat"}]},
        {"slug": "seven", "title": "Seven", "kind": "album", "tracks": [{"number": n, "title": f"Part {n}"} for n in range(1, 5)]},
    ],
}


class Parse(unittest.TestCase):
    def test_single(self):
        got = bw.parse_words(SINGLE)
        self.assertEqual(got["line"], "A short line: with a colon.")
        self.assertEqual(got["home_line"], "Quoted, and kept without the quotes.")
        self.assertEqual(got["story"], ["First paragraph, broken across two lines.", "Second paragraph."])
        self.assertEqual(got["lyrics"], {"1": "row one\n  row two keeps its indent\n# not a heading in here\n* nor a list, _nor_ emphasis\n\na new stanza"})
        self.assertEqual(got["track_titles"], {})

    def test_album_with_spanish_headings_tildes_and_a_gap(self):
        got = bw.parse_words(ALBUM)
        self.assertEqual(got["story"], ["Una sola frase."])
        self.assertEqual(got["lyrics"], {"1": "la la", "2": "beep\n\nboop", "4": "four"})
        self.assertEqual(got["track_titles"], {"1": "Opening", "2": "Self-Checkout", "4": "Skipped One"})
        self.assertEqual(got["home_line"], "")

    def test_lyrics_without_marks_still_work(self):
        got = bw.parse_words("## Lyrics\n\none\ntwo\n\n\n\nthree\n")
        self.assertEqual(got["lyrics"], {"1": "one\ntwo\n\nthree"})

    def test_unnumbered_track_headings_count_up(self):
        got = bw.parse_words("## Lyrics\n### Intro\n```\na\n```\n### Outro\n```\nb\n```\n")
        self.assertEqual(got["lyrics"], {"1": "a", "2": "b"})
        self.assertEqual(got["track_titles"], {"1": "Intro", "2": "Outro"})

    def test_empty_and_odd_files_do_not_crash(self):
        blank = {"line": "", "home_line": "", "story": [], "lyrics": {}, "track_titles": {}}
        for text in ("", "\n\n", "---\nline: x", "just some words with no headings", "## Lyrics\n```\n"):
            got = bw.parse_words(text)
            self.assertEqual(set(got), set(blank))
        self.assertEqual(bw.parse_words(""), blank)
        self.assertEqual(bw.parse_words("just some words with no headings"), blank)

    def test_windows_line_endings(self):
        got = bw.parse_words(SINGLE.replace("\n", "\r\n"))
        self.assertEqual(got["story"][1], "Second paragraph.")
        self.assertTrue(got["lyrics"]["1"].endswith("a new stanza"))
        self.assertNotIn("\r", json.dumps(got))


class Stub(unittest.TestCase):
    def test_single_stub_is_blank_but_valid(self):
        text = bw.stub(CATALOG["releases"][0])
        self.assertIn("# Paper Boat", text)
        self.assertEqual(bw.parse_words(text), {"line": "", "home_line": "", "story": [], "lyrics": {}, "track_titles": {}})

    def test_album_stub_lists_every_track(self):
        text = bw.stub(CATALOG["releases"][1])
        got = bw.parse_words(text)
        self.assertEqual(got["track_titles"], {"1": "Part 1", "2": "Part 2", "3": "Part 3", "4": "Part 4"})
        self.assertEqual(got["lyrics"], {})

    def test_filling_in_a_stub_works(self):
        text = bw.stub(CATALOG["releases"][1]).replace("line:", "line: Now it has one.", 1)
        text = text.replace("### 02 Part 2\n\n```text\n```", "### 02 Part 2\n\n```text\nwords at last\n```")
        text = text.replace("## Story\n", "## Story\n\nIt began.\n")
        got = bw.parse_words(text)
        self.assertEqual((got["line"], got["story"], got["lyrics"]), ("Now it has one.", ["It began."], {"2": "words at last"}))


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "catalog").mkdir()
        (self.root / "catalog" / "catalog.json").write_text(json.dumps(CATALOG), encoding="utf-8")
        (self.root / "words").mkdir()
        (self.root / "words" / "paper-boat.md").write_text(SINGLE, encoding="utf-8")
        self.out = self.root / "catalog" / "words.json"

    def tearDown(self):
        self.tmp.cleanup()

    def go(self, *flags):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return bw.main(["--root", str(self.root), *flags])

    def test_builds_json_and_starts_a_file_for_the_release_without_one(self):
        new_list = self.root / "new.txt"
        self.assertEqual(self.go("--new-list", str(new_list)), 0)
        words = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(words["schema"], 1)
        self.assertEqual(list(words["releases"]), ["paper-boat", "seven"])
        self.assertEqual(words["releases"]["paper-boat"]["line"], "A short line: with a colon.")
        self.assertEqual(words["releases"]["seven"]["lyrics"], {})
        self.assertTrue((self.root / "words" / "seven.md").exists())
        self.assertEqual(new_list.read_text(encoding="utf-8"), "seven\tSeven\n")

    def test_existing_words_are_never_rewritten(self):
        before = (self.root / "words" / "paper-boat.md").read_bytes()
        self.go()
        self.go()
        self.assertEqual((self.root / "words" / "paper-boat.md").read_bytes(), before)

    def test_second_run_changes_nothing_and_reports_no_new_files(self):
        self.go()
        first = self.out.read_bytes()
        stamp = self.out.stat().st_mtime_ns
        new_list = self.root / "new.txt"
        self.go("--new-list", str(new_list))
        self.assertEqual(self.out.read_bytes(), first)
        self.assertEqual(self.out.stat().st_mtime_ns, stamp)
        self.assertEqual(new_list.read_text(encoding="utf-8"), "")

    def test_check_mode_writes_nothing(self):
        self.assertEqual(self.go("--check"), 0)
        self.assertFalse(self.out.exists())
        self.assertFalse((self.root / "words" / "seven.md").exists())

    def test_warns_about_strays_and_extra_tracks(self):
        (self.root / "words" / "ghost.md").write_text("## Lyrics\n```\nboo\n```\n", encoding="utf-8")
        (self.root / "words" / "seven.md").write_text("## Lyrics\n### 09 Too Far\n```\nnine\n```\n", encoding="utf-8")
        words, created, warnings = bw.build(self.root)
        self.assertEqual(created, [])
        self.assertTrue(any("ghost.md matches no release" in w for w in warnings))
        self.assertTrue(any("track 9" in w for w in warnings))
        self.assertIn("ghost", words["releases"])

    def test_missing_catalog_is_an_error_not_a_crash(self):
        (self.root / "catalog" / "catalog.json").unlink()
        self.assertEqual(self.go(), 1)


if __name__ == "__main__":
    unittest.main()
